"""Integrity checks and GX10 paired replay for the TASK-022 MIR inventory."""
from array import array
import csv
import gzip
import hashlib
import json
from pathlib import Path
import random
from statistics import median
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "runs"
INVENTORY = "927354970fbd966bc0a7fdf92a310520660229393460c1d04365bf5010baf976"
BINARY = RUNS / "dom"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verified(data, expected):
    if sha(data) != expected:
        raise ValueError(f"Stale inventory or graph file, expected {expected}")
    return data


def validate(graph):
    edges = graph["successors"]
    if not edges or len(edges) > 4096:
        raise ValueError("Invalid MIR graph size")
    for group in [*edges, graph["cleanup"], graph["unreachable"]]:
        if not isinstance(group, list) or any(type(i) is not int or i not in range(len(edges)) for i in group):
            raise ValueError("Out-of-range graph index")
    reached = {0}
    queue = [0]
    for node in queue:
        for successor in edges[node]:
            if successor not in reached:
                reached.add(successor)
                queue.append(successor)
    if sorted(set(range(len(edges))) - reached) != graph["unreachable"]:
        raise ValueError("Reachability differs from inventory")
    return edges


def partition(package, counts, records):
    result = {unit: [] for unit in counts}
    seen = set()
    for graph in records:
        unit = graph["unit"]
        key = unit, graph["body"]
        if unit not in result or key in seen or graph["package"] != package:
            raise ValueError(f"Unexpected or duplicate graph {package} {key}")
        seen.add(key)
        result[unit].append(validate(graph))
    if {u: len(g) for u, g in result.items()} != counts:
        raise ValueError(f"Incomplete units in {package}")
    return result


def frozen(archive):
    inventory = json.loads(verified((ROOT / "hyp/assets" / INVENTORY).read_bytes(), INVENTORY))
    content = gzip.decompress(archive.read_bytes()).splitlines(keepends=True)
    units = {}
    for package, record in inventory["packages"].items():
        cfg = record["cfg"]
        data = verified(b"".join(content[:cfg["bodies"]]), cfg["graphs_sha256"])
        del content[:cfg["bodies"]]
        graphs = partition(package, cfg["units"], map(json.loads, data.splitlines()))
        units.update({f"{package}/{unit}": bodies for unit, bodies in graphs.items()})
    if content:
        raise ValueError("Unexpected graphs after last package")
    return units


def synthetic():
    # Diamond, irreducible loop, unreachable cycle feeding a reachable
    # join, duplicate and cleanup-style successors, entry backedge.
    graphs = [[[1, 2], [3], [3], []], [[1, 2], [2, 3], [1, 3], []],
              [[1], [1], [1, 3], [2]], [[1, 2, 1], [2], [0]]]
    rng = random.Random(520023)
    for n in (1, 2, 31, 32, 33, 127, 128, 129, 2213, 4096):
        graphs.append([[i+1] for i in range(n-1)] + [[0]])
        for _ in range(10):
            # Keep a spanning path and generate forward, back and cross edges.
            graphs.append([[i+1, rng.randrange(n)] for i in range(n-1)] + [[0]])
    return graphs


def encode(path, batches):
    data = array("I", [len(batches)])
    for batch in batches:
        data.append(len(batch))
        for edges in batch:
            data.append(len(edges))
            for targets in edges:
                data.append(len(targets))
                data.extend(targets)
    path.write_bytes(data.tobytes())


def execute(root, name, batches):
    target = root / name
    encode(target, batches)
    with target.with_suffix(".csv").open("w") as out, target.with_suffix(".log").open("w") as log:
        subprocess.run([BINARY, target], check=True, stdout=out, stderr=log, timeout=120)
    with target.with_suffix(".csv").open() as stream:
        samples = [{key: float(value) for key, value in row.items()} for row in csv.DictReader(stream)]
    result = []
    for i, batch in enumerate([sum(batches, []), *batches]):
        rows = [s for s in samples if s["batch"] == i]
        if [s["trial"] for s in rows] != list(range(1, 21)) or any(
                s["warps"]+s["ctas"] != len(batch) or s["blocks"] != sum(map(len, batch)) for s in rows):
            raise RuntimeError(f"Incomplete batch {i}")
        summary = {k: median(s[k] for s in rows) for k in rows[0] if k != "trial"}
        summary["paired_ratio"] = median(s["cpu_us"]/s["gpu_wall_us"] for s in rows)
        result.append(summary)
    return result


def main():
    root = Path(tempfile.mkdtemp(prefix="mir-graphs-", dir=RUNS))
    print(root, flush=True)
    archive = ROOT / "hyp/assets/77b17e4f121b2f907a264b76806c5576809d6870d3c0ae8e4c9c9ee596628cd7"
    start = time.monotonic_ns()
    units = frozen(archive)
    parsed = (time.monotonic_ns()-start)/1e6
    active = {u: b for u, b in units.items() if b}
    fixtures = synthetic()
    checks = execute(root, "checks", [fixtures])
    negative = subprocess.run([BINARY, root/"checks", "--corrupt"], capture_output=True, timeout=20)
    if negative.returncode != 2 or b"Dominator mismatch" not in negative.stderr:
        raise RuntimeError(f"Corrupted result check failed {negative}")
    (root/"mutation.log").write_bytes(negative.stderr)
    results = execute(root, "real", list(active.values()))
    if results[0]["reachable"] != results[0]["blocks"]:
        raise RuntimeError("Unexpected unreachable blocks in frozen inventory")
    summary = dict(inventory_sha256=INVENTORY, archive_sha256=sha(archive.read_bytes()),
                   binary_sha256=sha(BINARY.read_bytes()), samples_sha256=sha((root/"real.csv").read_bytes()),
                   source_sha256={p.name: sha(p.read_bytes()) for p in (Path(__file__), Path(__file__).with_name("dom.cu"))},
                   setup=(root/"real.log").read_text().strip(), parse_ms=parsed, synthetic=checks[0],
                   mutation=negative.stderr.decode().strip(), empty=[u for u in units if not units[u]],
                   all=results[0], units=dict(zip(active, results[1:], strict=True)))
    (root/"result.json").write_text(json.dumps(summary, indent=2))
    print(summary["setup"], summary["all"])
    print("Sum per-unit medians", {k: sum(row[k] for row in results[1:]) for k in ("cpu_us", "gpu_wall_us")})


if __name__ == "__main__":
    main()
