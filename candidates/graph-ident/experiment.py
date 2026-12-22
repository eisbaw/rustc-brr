"""Measure the identifier index in complete, resident four-unit builds."""

import importlib.util
import json
from pathlib import Path
import shutil
from statistics import median

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "source_graph", HERE.parent / "graph-source/experiment.py"
)
graph = importlib.util.module_from_spec(spec)
spec.loader.exec_module(graph)
graph.OUT = graph.ROOT / "runs" / HERE.name
prior = graph.OUT.parent / "lexer-runtime/gpu"
require = graph.require


def fingerprint():
    return {
        p.name if p != prior else "prior": graph.sha(p.read_bytes())
        for p in (prior, graph.OUT / "gpu", graph.OUT / "cpu")
    }


def check_names(root, source, versions):
    # Rename both definition and references. Equal-length positive and
    # negative spellings isolate the keyword predicate from failed lookup.
    for name in ("probe", "match"):
        folder = source / name
        shutil.copytree(source / "original", folder)
        table = folder / "unicode/tables.rs"
        text = table.read_text()
        require(text.count("bsearch_range_table") == 3, "search calls")
        table.write_text(text.replace("bsearch_range_table", name))
    accepted = {}
    denied = {}
    for dev, worker in versions.items():
        valid = graph.run(root, source, "name-" + dev, worker, ["probe", "original"])
        accepted[dev] = valid["hashes"]
        denied[dev] = graph.run(
            root, source, "reserved-" + dev, worker, ["match", "original"], fail=True
        )
        require("rejection xid=2 " in denied[dev], dev)
    require(all(x == accepted["cpu"] for x in accepted.values()), accepted)
    return dict(accepted=accepted, denied=denied)


def main():
    identity = graph.raw.control.preflight()
    before = fingerprint()
    require(before["gpu"] != before["prior"], "control alias")
    root = graph.main()
    source = root / "inputs"
    full = json.loads((root / "results.json").read_text())
    expected = full["valid"]["gpu"]["hashes"]
    require(
        expected["original"]
        == "4326e65978b8e1a05c98a8b37f6dbb76405c8f119ab8f43563eb336244772bcc",
        "E-1cbead12 drift",
    )
    control = graph.run(root, source, "valid-prior", prior, graph.CASES)
    require(control["hashes"] == expected, "old GPU edit drift")
    names = check_names(root, source, dict(cpu="cpu", prior=prior, gpu="gpu"))
    require(names["accepted"]["gpu"]["original"] == expected["original"], "sibling")
    comparisons = {}
    for width in (1, 8):
        prior_trace = graph.run(
            root, source, f"nsys-prior-{width}", prior, graph.CASES[:width], trace=True
        )
        require(
            prior_trace["hashes"] == {k: expected[k] for k in graph.CASES[:width]},
            "trace drift",
        )
        for trace, step in (
            (prior_trace, "indexTokens"),
            (full["traces"][str(width)], "indexNames"),
        ):
            times = trace["trace"]["warm_ns"]
            print(
                width,
                step,
                times["graph_tables::" + step],
                "resolve",
                times["graph_tables::resolveIndexed"],
                "lower",
                times["graph_tables::lowerBodies"],
            )
        pairs = []
        for i in range(6):
            row = {}
            for key, worker in (("prior", prior), ("gpu", "gpu"))[
                :: (-1 if i % 2 else 1)
            ]:
                result = graph.run(
                    root,
                    source,
                    f"paired-{width}-{i}-{key}",
                    worker,
                    ["original"] * width,
                    rounds=13,
                )
                require(
                    result["hashes"] == {"original": expected["original"]},
                    "paired drift",
                )
                row[key] = result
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
        comparisons[width] = dict(
            pairs=pairs, ratios=ratios, summary=summary, prior_trace=prior_trace
        )
    require(
        fingerprint() == before and graph.raw.control.preflight() == identity,
        "input drift",
    )
    graph.write(
        root / "comparison.json",
        dict(workers=before, names=names, control=control, widths=comparisons),
    )
    print(root / "comparison.json")


if __name__ == "__main__":
    main()
