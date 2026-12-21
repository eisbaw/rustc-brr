"""Fresh release builds of the same workspace under three compiler schedules."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import random
import re
from statistics import median
import subprocess
import sys
import tempfile
import time

from workload import workspace, LIBRARIES, SEED, CHANNELS, STAGES

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "source-flat-cpu"))
import compare_flat as flat
from compare_flat import sg, graph, control, require, sha, baseline, Service, WORKERS
import tracing

MODES = ("stock", "cpu", "gpu")


def worker(folder, mode, warm):
    return Service(folder, executable=WORKERS[mode], large=True, slots=4, warm=warm)


def build(folder, work, mode, service):
    folder.mkdir()
    target = folder / "target"
    env = graph.env(target, "stock" if mode == "stock" else "disabled")
    if service:
        flat.verify_service(service, mode)
        env.update(service.env, RUSTC_GPU_SOURCE_RLIB=",".join(LIBRARIES),
                   RUSTC_GPU_BACKEND=str(sg.CLIENT))
        offset = len(service.rows())
    cmd = sg.corpus.build_command("driver", "release")
    start = time.monotonic_ns() // 1000
    row = baseline.invoke(cmd, work, env, folder / "cargo")
    row.update(start_us=start, end_us=time.monotonic_ns() // 1000, mode=mode)
    if service:
        row["requests"] = service.completed(offset + len(LIBRARIES))[offset:]
    return row


def verify(folder, row, expected):
    target = folder / "target"
    units = [m for m in map(json.loads, (folder / "cargo.jsonl").read_text().splitlines())
             if m["reason"] == "compiler-artifact"]
    require(len(units) == 1 + len(LIBRARIES) and not any(u["fresh"] for u in units)
            and {u["target"]["name"] for u in units} == {"driver", *LIBRARIES}, "freshness")
    stderr = (folder / "cargo.stderr").read_text()
    if row["mode"] != "stock":
        records = sg.receipts(stderr, LIBRARIES)
        requests = sg.physical(row, row.pop("requests"), stderr, records, set(LIBRARIES))
        row.update(physical=requests, objects={},
                   worker_us=sum(r["complete"] - r["begin"] for r in requests.values()))
        for unit in units:
            name = unit["target"]["name"]
            if name == "driver":
                continue
            archive, = [Path(p) for p in unit["filenames"] if p.endswith(".rlib")]
            obj = sg.member(archive)
            require(graph.fingerprint(obj) == records[name]["object"], "wrong ELF")
            symbols = graph.text_symbols(archive)
            entries = [re.fullmatch(r"g32([0-9a-f]{32})_13003_step([0-9]+)", s) for s in symbols]
            require(len(entries) == CHANNELS * STAGES and all(entries)
                    and {int(e[2]) for e in entries} == set(range(CHANNELS * STAGES)),
                    "incomplete function set")
            scope, = {e[1] for e in entries}
            raw = sg.source_bytes(name, Path(unit["target"]["src_path"]), scope.encode())
            require(graph.fingerprint(raw) == records[name]["request"], "wrong source")
            row["objects"][name] = sha(obj)
    else:
        require("GPU receipt" not in stderr, "dispatch in stock build")
    binary = target / "release/driver"
    row.update(binary=sha(binary.read_bytes()), size=binary.stat().st_size)
    elapsed = []
    for x, output in expected.items():
        t = time.monotonic_ns()
        actual = subprocess.check_output([binary, str(x)], timeout=15)
        elapsed.append(time.monotonic_ns() - t)
        require(actual == output, f"incorrect native output for {x}")
    row["launch_ns"] = median(elapsed)
    (folder / "result.json").write_text(json.dumps(row, indent=2))
    print(folder.name, round(row["wall_ns"] / 1e6, 3), "ms", flush=True)


def pair(rows):
    for key in ("objects", "binary"):
        require(rows["cpu"][key] == rows["gpu"][key], f"mismatch in {key}")


def diagnostics(root, services):
    """Same driver protocol as a library build. Reject an answer for a broken query."""
    examples = {
        "valid": (0, "const A:u64=B+1; const B:u64=3; pub fn run(x:u64)->u64{x+A}"),
        "cycle": (13, "const A:u64=B+1; const B:u64=A; pub fn run(x:u64)->u64{x+A}"),
        "collision": (11, "const run:u64=3; pub fn run(x:u64)->u64{x+run}"),
        "overflow": (12, "const A:u32=4294967295+1; pub fn run(x:u32)->u32{x+A}"),
    }
    for case, (code, source) in examples.items():
        src = root / (case + ".rs")
        src.write_text(source + "\n")
        data = sg.source_bytes("fixture", src, b"0" * 32)
        replies = []
        for service in services.values():
            env = dict(flat.check.env_for(root), **service.env)
            reply = subprocess.run([sg.CLIENT], input=data, capture_output=True,
                                   env=env, timeout=30, check=True).stdout
            require(reply.startswith(b"\x7fELF") if case == "valid" else
                    len(reply) == 32 and reply.startswith(b"HIR!" + code.to_bytes(4, "little")), case)
            replies.append(reply)
        require(replies[0] == replies[1], "different result for " + case)


def run():
    os.sched_setaffinity(0, flat.CPUS)
    require(os.sched_getaffinity(0) == flat.CPUS, "affinity")
    root = Path(tempfile.mkdtemp(prefix="source-queries-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    baseline.check_cargo_config(root)
    work = root / "workspace"
    expected = workspace(work, graph.env(root / "lock", "stock"))
    pin = control.preflight()
    identity = dict(flat.identity(), pin=pin, candidate=control.verified_candidate(flat.check.RUSTC, pin["fork"]),
                    affinity=sorted(flat.CPUS), seed=SEED,
                    sources={p.name: sha(p.read_bytes()) for p in HERE.glob("*.py")},
                    compilers={str(p): sha(p.read_bytes()) for p in (control.RUSTC, flat.check.RUSTC)})
    (root / "identity.json").write_text(json.dumps(identity, indent=2))
    rng = random.Random(SEED)
    summary = {}
    cold = {}
    for mode in MODES:
        folder = root / ("cold-" + mode)
        with ExitStack() as stack:
            service = stack.enter_context(worker(root / (mode + "-once"), mode, False)) if mode in WORKERS else None
            row = build(folder, work, mode, service)
        row["total_ns"] = service.stats["elapsed_ns"] if service else row["wall_ns"]
        verify(folder, row, expected)
        cold[mode] = row
    pair(cold)
    summary["cold_ms"] = {m: r["total_ns"] / 1e6 for m, r in cold.items()}
    blocks = []
    with ExitStack() as stack:
        services = {m: stack.enter_context(worker(root / m, m, True)) for m in WORKERS}
        for i in range(4):
            rows = {}
            for mode in rng.sample(MODES, len(MODES)):
                folder = root / f"warm-{i}-{mode}"
                row = build(folder, work, mode, services.get(mode))
                verify(folder, row, expected)
                rows[mode] = row
            pair(rows)
            if i:
                blocks.append(rows)
        diagnostics(root, services)
    summary["startup_ms"] = {m: s.stats["startup_ns"] / 1e6 for m, s in services.items()}
    for key in ("wall_ns", "launch_ns", "size", "worker_us"):
        summary[key] = {m: median(b[m][key] for b in blocks) for m in MODES if key in blocks[0][m]}
    summary["paired_over_gpu"] = {
        m: median(b[m]["wall_ns"] / b["gpu"]["wall_ns"] for b in blocks) for m in MODES[:2]}
    # Keep tracing and the extra build out of the three measured blocks.
    with Service(root / "profile", large=True, slots=4, warm=True, trace=True) as service:
        row = build(root / "traced", work, "gpu", service)
    verify(root / "traced", row, expected)
    pair({"cpu": cold["cpu"], "gpu": row})
    activity = tracing.inspect(service, row["wall_ns"])
    (root / "activity.json").write_text(json.dumps(activity, indent=2))
    summary["diagnostic"] = {k: activity[k] for k in ("overlap_us", "kernel_union_ns", "fraction")}
    (root / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    run()
