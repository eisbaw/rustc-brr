"""TASK-065. Replay observed provider dependencies, with no compilation in the timed region."""
import argparse
import csv
from graphlib import TopologicalSorter
import hashlib
import json
from pathlib import Path
from statistics import median
import subprocess
import tempfile


def graph(path):
    nodes, sorter = {}, TopologicalSorter()
    inputs = {}
    for graph in path:
        raw = graph.read_bytes()
        inputs[str(graph)] = hashlib.sha256(raw).hexdigest()
        for key, node in json.loads(raw).items():
            deps = [(graph, d) for d in node["needs"]]
            if len(set(deps)) != len(deps):
                raise ValueError(f"duplicate edge from {key}")
            root = (graph, int(key))
            nodes[root] = node["duration_ns"], deps
            sorter.add(root, *deps)
    sorter.prepare()
    waves, ids, rows = [], {}, []
    while sorter.is_active():
        batch = sorted(sorter.get_ready())
        waves.append(len(batch))
        rows.append(str(len(batch)))
        for k in batch:
            duration, deps = nodes[k]
            ids[k] = len(ids)
            rows.append(" ".join(map(str, (duration, len(deps), *(ids[d] for d in deps)))))
        sorter.done(*batch)
    return dict(inputs=inputs, waves=waves, max_edges=max(len(d) for _, d in nodes.values())), rows


def replay(root, files):
    root.mkdir()
    info, rows = graph(files)
    data = root / "input.txt"
    data.write_text("\n".join([str(len(info["waves"])), *rows]) + "\n")
    with (root / "samples.csv").open("x") as out, (root / "stderr").open("x") as err:
        subprocess.run(["runs/analysis-layout", data], stdout=out, stderr=err, check=True, timeout=60)
    with (root / "samples.csv").open() as f:
        samples = list(csv.DictReader(f))
    for layout in ("indexed", "pointers", "tiled"):
        group = [s for s in samples if s["layout"] == layout]
        if sorted(int(s["round"]) for s in group) != list(range(1, 14)):
            raise ValueError(f"incomplete samples for {layout}")
        result = {k: median(float(s[k]) for s in group) for k in group[0] if k not in ("round", "layout")}
        result["device_bytes_per_root"] = result["device_bytes"] / result["nodes"]
        info[layout] = result
    (root / "result.json").write_text(json.dumps(info, indent=2))
    print(root.name, json.dumps(info))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path, default=Path("runs/query-schedule-qoqhq6eg"))
    source = parser.parse_args().source
    root = Path(tempfile.mkdtemp(prefix="analysis-layout-", dir="runs"))
    print(root, flush=True)
    identity = dict(gpu=subprocess.check_output(
        ["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv"], text=True),
        nvcc=subprocess.check_output(["nvcc", "--version"], text=True),
        binary=hashlib.sha256(Path("runs/analysis-layout").read_bytes()).hexdigest())
    (root / "identity.json").write_text(json.dumps(identity, indent=2))
    files = [source / f"{name}-stock-queries" / "roots.json" for name in ("generic", "derive-json")]
    replay(root / "itertools", files[:1])
    replay(root / "mixed", files)


if __name__ == "__main__":
    main()
