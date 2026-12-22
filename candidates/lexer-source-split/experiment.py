"""Measure parse scheduling while keeping the complete raw compiler response fixed."""

import json
import os
from pathlib import Path
import runpy
import shutil
from statistics import median
import subprocess
import sys
import tempfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
graph = SimpleNamespace(
    **runpy.run_path(str(HERE.parent / "lexer-source-graph/experiment.py"))
)
raw = graph.raw
require = raw.require
SIZE = graph.base.verify.SIZE + graph.contracts.SIZE
POLICIES = ("graph", "split", "arms")
MODES = ("cpu-indexed", "parallel")
# Frozen 21-case external reference from E-34d6e775. Only the checker
# reads this. The fresh worker directories receive three original files.
REFERENCE = "12cc3c92f1f52d3682655ce1e03c71c1a686150eeb87569a656de72bbdd518e8"


def workers(policy):
    return raw.ROOT / "runs" / ("lexer-source-" + policy)


def binaries():
    return {
        k: [raw.sha((workers(k) / name).read_bytes()) for name in ("cpu", "gpu")]
        for k in POLICIES
    }


def run(folder, case, policy, mode, n):
    t = raw.launch(mode, folder, n, output=workers(policy), response=SIZE)
    require(
        raw.sha((folder / (mode + ".bin")).read_bytes()) == case["response"],
        (folder, mode),
    )
    return t


def witness(d, policy, product):
    # This run additionally reads the private parse trees after completion.
    target = d / "diagnostic.bin"
    proc = subprocess.run(
        [workers(policy) / "gpu", d / "src", target, "1"],
        cwd=d,
        timeout=60,
        check=True,
        env=dict(raw.ENV, LEXER_FRAGMENT_AUDIT="1"),
        capture_output=True,
    )
    require(
        target.read_bytes() == (d / "parallel.bin").read_bytes(), "changed diagnostic"
    )
    (d / "fragments.log").write_bytes(proc.stdout)
    rows = proc.stdout.decode().splitlines()
    head, count = rows[0].split()
    require(head == "reserved" and 0 < int(count) <= 384, head)
    parents = {}
    ids = set()
    for line in rows[1:-1]:
        tag, *values = line.split()
        owner, *args = map(int, values)
        require(0 < owner <= len(product["owners"]), owner)
        tree = product["owners"][owner - 1]
        if tag == "parent":
            (n,) = args
            require(owner not in parents and 0 < n <= tree["count"], line)
            parents[owner] = dict(
                path=tree["path"], skeleton=n, inserted=0, blocks=0, arms=0
            )
            last = 0
        else:
            require(tag == "fragment", tag)
            pos, slot, op, n, first, end = args
            parent = parents[owner]
            start = pos + parent["inserted"]
            require(
                slot not in ids
                and 1 <= slot <= int(count)
                and 0 < pos <= parent["skeleton"]
                and 1 <= n
                and first >= last
                and first < end <= product["tokens"] + 1,
                line,
            )
            ids.add(slot)
            last = end
            require(tree["graph"][start]["op"] == op and op in (1, 13), line)
            todo = [start]
            reached = set()
            while todo:
                j = todo.pop()
                require(j not in reached, j)
                reached.add(j)
                todo.extend(tree["graph"][j]["children"])
            require(reached == set(range(start, start + n)), line)
            parent["inserted"] += n - 1
            parent["blocks" if op == 1 else "arms"] += 1
    for i, p in parents.items():
        require(p["skeleton"] + p["inserted"] == product["owners"][i - 1]["count"], p)
    arms = sum(p["arms"] for p in parents.values())
    require(
        bool(arms) == (policy == "arms")
        and sum(p["blocks"] for p in parents.values()) > 0,
        parents,
    )
    return dict(reserved=int(count), consumed=len(ids), parents=parents)


def screen(source):
    raw_bytes = (source / "results.json").read_bytes()
    require(raw.sha(raw_bytes) == REFERENCE, "expected E-34d6e775 results")
    cases = json.loads(raw_bytes)["cases"]
    root = Path(tempfile.mkdtemp(dir=raw.ROOT / "runs", prefix="subtrees-"))
    print(root, flush=True)
    identity = raw.control.preflight()
    core = json.loads((source / "identity.json").read_text())["core"]
    os.sched_setaffinity(0, {core})
    require(os.sched_getaffinity(0) == {core}, "affinity")
    raw.write(root / "identity.json", dict(**identity, core=core))
    report = dict(
        reference=REFERENCE, workers=binaries(), cases={}, trials=[], trace={}, audit={}
    )
    for name, c in cases.items():
        src = source / name / "src"
        require([raw.sha(f) for f in raw.inputs(src)] == c["sha256"], name)
        row = report["cases"][name] = dict(response=c["response"], sources=c["sha256"])
        for policy in POLICIES:
            folder = root / policy / name
            shutil.copytree(src, folder / "src")
            row[policy] = {mode: run(folder, c, policy, mode, 2) for mode in MODES}
        print(name, "equal", flush=True)
    original = cases["original"]
    # Interleave six orders. Exclude the first iteration of each process.
    for i in range(6):
        order = POLICIES[i % 3 :] + POLICIES[: i % 3]
        group = {}
        for policy in order[::-1] if i >= 3 else order:
            folder = root / policy / f"trial-{i}"
            shutil.copytree(root / policy / "original/src", folder / "src")
            group[policy] = {
                mode: run(folder, original, policy, mode, 16)
                for mode in (MODES if i % 2 else MODES[::-1])
            }
        report["trials"].append(group)
        print(
            i,
            {p: round(g["parallel"]["median_ns"] / 1000) for p, g in group.items()},
            flush=True,
        )
    for policy in POLICIES:
        work = root / policy
        report["trace"][policy] = raw.profile(
            work,
            "parallel",
            output=workers(policy),
            reference="cpu-indexed",
            response=SIZE,
            extra=8 if policy == "graph" else 10,
        )
        if policy != "graph":
            d = work / "original"
            product = graph.decode(raw, d, "parallel")
            report["audit"][policy] = dict(
                original=graph.base.trap(d, workers(policy)),
                edit=graph.base.trap(work / "view_edit", workers(policy)),
                fragments=witness(d, policy, product),
            )
    require(binaries() == report["workers"], "changed worker")
    report["warm_us"] = {
        p: {
            m: median(g[p][m]["median_ns"] for g in report["trials"]) / 1000
            for m in MODES
        }
        for p in POLICIES
    }
    raw.write(root / "results.json", report)
    print(report["warm_us"])
    print(root / "results.json")


if __name__ == "__main__":
    screen(Path(sys.argv[1]).resolve(strict=True))
