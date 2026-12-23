"""Compare DMA and mapped CUDA graph boundaries through file publication."""

from collections import Counter
import importlib.util
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "source_graph", HERE.parent / "graph-source/experiment.py"
)
graph = importlib.util.module_from_spec(spec)
spec.loader.exec_module(graph)
OUT = graph.OUT = graph.ROOT / "runs" / HERE.name
prior = OUT.parent / "graph-ident/gpu"
require = graph.require


def fingerprint():
    paths = [
        prior,
        prior.with_name("cpu"),
        OUT / "gpu",
        OUT / "cpu",
        prior.with_name("dependencies.gpu.o"),
        OUT.parent / "lexer-runtime/lexer.gpu.o",
    ]
    return {str(p.relative_to(OUT.parent)): graph.sha(p.read_bytes()) for p in paths}


def inventory(folder, width, mapped):
    log = json.loads((folder / "timeline.json").read_text())
    if mapped:
        require(
            log.get("link_edges", 0) == graph.delivery_edges(folder),
            "delivery trace mismatch",
        )
    report = graph.timeline(**log, width=width, rounds=3, mapped=mapped)
    # Compare complete per-graph kernel identities and launch dimensions.
    # Source edits can change the number of tiles, so compare a multiset
    # of graphs rather than assuming a stable client-to-graph numbering.
    nodes = {}
    for r in log["kernels"] + log["clears"]:
        group = nodes.setdefault(r["graphNodeId"] >> 32, [])
        if "name" in r:
            if mapped and r["name"].split("(")[0] in (
                "source_graph::ingest",
                "source_graph::deliver",
            ):
                continue
            group.append((r["name"], r["blockX"], r["gridX"]))
        else:
            group.append(("clear", r["bytes"]))
    return report, Counter(tuple(sorted(v)) for v in nodes.values())


def paired(root, width, expected):
    source = root / "inputs"
    control = graph.run(
        root, source, f"nsys-prior-{width}", prior, graph.CASES[:width], trace=True
    )
    require(
        control["hashes"] == {k: expected[k] for k in graph.CASES[:width]}, "DMA trace"
    )
    old, before = inventory(root / f"nsys-prior-{width}", width, False)
    new, after = inventory(root / f"nsys-{width}", width, True)
    require(before == after, "changed compiler nodes")
    for kind, trace in (("DMA", old), ("mapped", new)):
        print(width, kind, trace["schedule"][1:], trace["bodies"])
    return dict(measure(root, width, expected, prior), prior_trace=control)


def measure(root, width, expected, baseline):
    source = root / "inputs"
    pairs = []
    for i in range(6):
        row = {}
        for label, worker in (("prior", baseline), ("gpu", "gpu"))[
            :: (-1 if i % 2 else 1)
        ]:
            value = graph.run(
                root,
                source,
                f"pair-{width}-{i}-{label}",
                worker,
                ["original"] * width,
                rounds=13,
            )
            require(value["hashes"] == {"original": expected["original"]}, label)
            row[label] = value
        pairs.append(row)
    ratios = [r["gpu"]["warm_ns"] / r["prior"]["warm_ns"] for r in pairs]
    summary = {
        dev: {
            field: median(r[dev][field] for r in pairs)
            for field in ("cold_ns", "warm_ns", "teardown_ns")
        }
        for dev in ("prior", "gpu")
    }
    print(width, summary, "paired new/prior", median(ratios), ratios)
    return dict(pairs=pairs, ratios=ratios, summary=summary)


def main():
    before = fingerprint()
    require(before["graph-ident/gpu"] != before["graph-mapped/gpu"], "control alias")
    require(before["graph-ident/cpu"] == before["graph-mapped/cpu"], "CPU control")
    root = graph.main(mapped=True)
    full = json.loads((root / "results.json").read_text())
    expected = full["valid"]["gpu"]["hashes"]
    require(
        expected["original"]
        == "4326e65978b8e1a05c98a8b37f6dbb76405c8f119ab8f43563eb336244772bcc",
        "E-afbfc786 drift",
    )
    control = graph.run(root, root / "inputs", "valid-prior", prior, graph.CASES)
    require(control["hashes"] == expected, "prior GPU edit drift")
    widths = {width: paired(root, width, expected) for width in (1, 8)}
    require(fingerprint() == before, "worker drift")
    graph.write(
        root / "comparison.json", dict(workers=before, control=control, widths=widths)
    )
    print(root / "comparison.json")


if __name__ == "__main__":
    main()
