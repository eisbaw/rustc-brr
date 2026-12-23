"""Verify stable GPU declaration order and bounded staging across raw builds."""

from collections import Counter
import json
from pathlib import Path
import runpy
import shutil
from statistics import median

HERE = Path(__file__).resolve().parent
mapped = runpy.run_path(str(HERE.parent / "graph-mapped/experiment.py"))
graph = mapped["graph"]
require = graph.require
OUT = graph.OUT = graph.ROOT / "runs" / HERE.name
prior = OUT.parent / "graph-mapped/gpu"
# sizeof(syntax::Arena), including the trailing padding in the baseline.
ARENA = 10782936
COMPACT = 5038616


def check_trace(folder, width, size):
    trace, counts = mapped["inventory"](folder, width, True)
    nodes = Counter()
    for group, n in counts.items():
        # Exactly one arena reset per graph replay. All other nodes and
        # clearing sizes must still match for the independently edited inputs.
        clear = ("clear", size)
        require(group.count(clear) == 3, "arena reset count")
        nodes[tuple(x for x in group if x != clear)] += n
    log = json.loads((folder / "timeline.json").read_text())
    seen = Counter()
    times = []
    for r in sorted(log["clears"], key=lambda x: x["start"]):
        if r["bytes"] == size:
            node = r["graphNodeId"]
            if seen[node]:
                times.append(r["end"] - r["start"])
            seen[node] += 1
    require(len(times) == width * 2 and len(seen) == width, seen)
    return nodes, dict(arena=size, warm_clear_ns=median(times), trace=trace)


def overflow(root):
    src = root / "inputs"
    shutil.copytree(src / "original", src / "overflow")
    with (src / "overflow/lexer/lib.rs").open("a") as out:
        for i in range(183):
            print(f"\npub fn extra_{i}() -> bool {{ true }}", file=out)
    results = {}
    for dev in graph.DEVICES:
        err = graph.run(
            root, src, "overflow-" + dev, dev, ["overflow", "original"], fail=True
        )
        require("rejection xid=0 program=1 owners=257 accepted=0 " in err, err)
        results[dev] = err
    return results


def fingerprint():
    return {
        str(p.relative_to(OUT.parent)): graph.sha(p.read_bytes())
        for p in (prior, OUT / "gpu", OUT / "cpu")
    }


def main():
    hashes = fingerprint()
    require(len(set(hashes.values())) == 3, "worker alias")
    root = graph.main(mapped=True)
    full = json.loads((root / "results.json").read_text())
    expected = full["valid"]["gpu"]["hashes"]
    require(
        expected["original"]
        == "4326e65978b8e1a05c98a8b37f6dbb76405c8f119ab8f43563eb336244772bcc",
        "E-5dee7f37 drift",
    )
    source = root / "inputs"
    control = graph.run(root, source, "valid-prior", prior, graph.CASES)
    require(control["hashes"] == expected, "prior GPU edit drift")
    scratch = [
        int(x["resources"].split("scratch=")[1])
        for x in (control, full["valid"]["gpu"])
    ]
    require(scratch[0] - scratch[1] == ARENA - COMPACT, scratch)
    denied = overflow(root)
    print("scratch", scratch, "overflow", denied)
    widths = {}
    for width in (1, 8):
        trace = graph.run(
            root,
            source,
            f"nsys-prior-{width}",
            prior,
            graph.CASES[:width],
            trace=True,
            mapped=True,
        )
        require(trace["hashes"] == {k: expected[k] for k in graph.CASES[:width]}, width)
        left, old = check_trace(root / f"nsys-prior-{width}", width, ARENA)
        right, new = check_trace(root / f"nsys-{width}", width, COMPACT)
        require(left == right, "changed launch inventory")
        print(width, old["warm_clear_ns"], new["warm_clear_ns"])
        widths[width] = dict(
            mapped["measure"](root, width, expected, prior), old=old, new=new
        )
    require(hashes == fingerprint(), "worker drift")
    graph.write(
        root / "comparison.json",
        dict(
            workers=hashes,
            control=control,
            scratch=scratch,
            overflow=denied,
            widths=widths,
        ),
    )
    print(root / "comparison.json")


if __name__ == "__main__":
    main()
