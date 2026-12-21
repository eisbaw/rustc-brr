"""Simultaneous Cargo self-profile and Nsight tracing, excluded from latency trials."""
from collections import defaultdict
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

import graph
from graph import PACKAGE, SELECTED, baseline, check, control, corpus, require, sha
import report


def invoke(root):
    # This process runs inside nsys. The measured interval starts immediately
    # before launching Cargo, so it excludes profiler startup and export.
    work, target = graph.workspace(root / "trial")
    env = graph.env(target, "gpu")
    env["RUSTFLAGS"] = f"-Zself-profile={root} -Zself-profile-events=default"
    command = corpus.build_command(PACKAGE, "release") + ["--timings"]
    started = time.time_ns()
    baseline.invoke(command, work, env, root / "cargo")
    (root / "flags.json").write_text(json.dumps(dict(start_ns=started, flags=env["RUSTFLAGS"])))


def device(root, libraries):
    with sqlite3.connect(root / "device.sqlite") as db:
        ops = db.execute("""
            SELECT globalPid,value,gridX,blockX,start,end FROM CUPTI_ACTIVITY_KIND_KERNEL
            JOIN StringIds ON shortName=id ORDER BY start""").fetchall()
        copies = db.execute("""
            SELECT globalPid,copyKind,bytes,start,end FROM CUPTI_ACTIVITY_KIND_MEMCPY
            ORDER BY start""").fetchall()
    require(len(copies) == 2 and copies[0][0] != copies[1][0], copies)
    exports = {}
    schedules = [
        ["discover", "specialize", "check_typed", "optimize", "lower_memory"],
        ["simplify", "lower_wide"],
    ]
    for name, copy, sequence in zip(SELECTED, copies, schedules):
        pid, kind, size, _, finish = copy
        seq = [op[1:] for op in ops if op[0] == pid]
        info = libraries[name]
        require(kind == 1 and size == info["upload"], (copy, info))
        require([k[0] for k in seq] == sequence + ["plan", "write_object", "publish"], seq)
        require(finish <= seq[0][3], copy)
        for label, blocks, threads, _, _ in seq:
            special = {"plan": (1, 128), "discover": (1, 128),
                       "check_typed": ((info["items"] + 63) // 64, 64),
                       "publish": (min(info["ops"], 1024), 256)}
            require((blocks, threads) == special.get(label, (info["items"], 128)), seq)
        exports[name] = dict(upload=copy, kernel_grid_threads_start_end_ns=seq)
    require(sum(len(x["kernel_grid_threads_start_end_ns"]) for x in exports.values())
            == len(ops), "unknown GPU activity")
    end = total = 0
    for *_, start, stop in ops:
        total += max(0, stop - max(start, end))
        end = max(stop, end)
    a, b = [v["kernel_grid_threads_start_end_ns"] for v in exports.values()]
    return dict(processes=exports, kernel_union_ns=total, inter_library_gap_ns=b[0][3]-a[-1][4],
                sqlite=sha((root / "device.sqlite").read_bytes()),
                trace=sha((root / "device.nsys-rep").read_bytes()))


def stages(root):
    measureme = control.ROOT / "runs/measureme"
    require(control.output("git", "rev-parse", "HEAD", cwd=measureme)
            == "d3d4cac8b18d53b55e6d5425371a4422c9d83c86", measureme)
    subprocess.run([measureme / "target/release/crox", "--dir", root,
                    "--minimum-duration", "1"], cwd=root, check=True)
    data = json.loads((root / "chrome_profiler.json").read_text())
    names = {r["pid"]: r["args"]["name"] for r in data if r["name"] == "process_name"}
    # Cargo probes the target with --print using a fictitious crate called ___.
    # Exclude only the probe after checking it never ran a compiler pipeline.
    for pid, name in list(names.items()):
        if name == "___":
            labels = {r["name"] for r in data if r["ph"] == "X" and r["pid"] == pid}
            require(labels <= {"drop_compiler"}, labels)
            del names[pid]
    require(len(names) == len(graph.UNITS) and set(names.values()) == graph.UNITS, names)
    events = defaultdict(lambda: defaultdict(list))
    for r in data:
        if r["ph"] != "X":
            continue
        label = r["name"]
        if label in report.LOOKUP or label in ("gpu_worker", "gpu_pack", "generate_crate_metadata"):
            events[names[r["pid"]]][label].append((r["ts"], r["ts"] + r["dur"]))
    # Per-label union only. Nested labels overlap and cannot be summed.
    rows = {}
    for name in graph.UNITS:
        row = rows[name] = {}
        for label, intervals in events[name].items():
            total = end = 0
            for start, stop in sorted(intervals):
                total += max(0, stop - max(start, end))
                end = max(stop, end)
            row[label] = total
        require(bool(row.get("gpu_worker")) == (name in SELECTED), (name, row))
        require(bool(row.get("LLVM_module_codegen_emit_obj")) != (name in SELECTED), (name, row))
    return rows


def trace(root):
    folder = root / "trace"
    folder.mkdir()
    check.run(folder, ["nsys", "profile", "--trace=cuda", "--sample=none", "--cpuctxsw=none",
                       "--export=sqlite", "-o", "device", sys.executable, __file__, folder],
              cwd=folder)
    wall = json.loads((folder / "cargo.json").read_text())["wall_ns"]
    info = graph.inspect(folder / "cargo", folder / "trial/target", "gpu",
                         reference=root / "capture")
    dev = device(folder, info["libraries"])
    return dict(artifacts=info, wall_ns=wall, kernel_fraction=dev["kernel_union_ns"]/wall,
                device=dev, self_profile_us=stages(folder))


if __name__ == "__main__":
    invoke(Path(sys.argv[1]))
