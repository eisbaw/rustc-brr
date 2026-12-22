"""Diagnostic-only cross-process and device receipts for HIR4."""
import json
import os
import re
import sqlite3
import struct
import subprocess

from check import control, require, sha


def process(out, compiler, worker):
    execs = re.findall(r'execve\("([^"]+)"[^\n]*?= 0', (out / "exec").read_text())
    require([os.path.realpath(s) for s in execs] ==
            [os.path.realpath(p) for p in (compiler, compiler, worker)], execs)
    # A rustc process that only projects resolved syntax must be distinct
    # from the declaration-only metadata process. Never merge their queries.
    files = list(out.glob("*.mm_profdata"))
    require(len(files) == 2, files)
    roles = {}
    for path in files:
        dest = out / path.stem
        dest.mkdir()
        path.rename(dest / path.name)
        subprocess.run([control.ROOT / "runs/measureme/target/release/crox", "--dir", dest,
                        "--minimum-duration", "0"], cwd=dest, check=True)
        data = json.loads((dest / "chrome_profiler.json").read_text())
        events = {e["name"] for e in data if e["ph"] == "X"}
        blocked = {"typeck_root", "mir_built", "mir_borrowck", "optimized_mir", "thir_body",
                   "collect_and_partition_mono_items", "LLVM_module_codegen_emit_obj", "codegen_unit"}
        require(not blocked & events, (path, blocked & events))
        if "parse_crate" in events:
            require("hir_crate_items" in events and not events & {"gpu_worker", "write_crate_metadata",
                    "required_analysis"}, (path, events))
            role = "projection"
        else:
            require({"gpu_worker", "write_crate_metadata"} <= events, (path, events))
            role = "metadata"
        roles[role] = dict(file=path.name, events=sorted(events))
    require(len(roles) == 2, "missing projection or metadata process")
    return dict(execs=execs, roles=roles)


def digest(data):
    value = 0xcbf29ce484222325
    for byte in data:
        value = (value ^ byte) * 0x100000001b3 & 0xffffffffffffffff
    return struct.pack("<Q", value)


def profile(root, worker):
    folder = root / "capture"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GPU_", "RUSTC_GPU_"))}
    env["RUSTC_GPU_ANALYSIS_RLIB"] = "gpu"
    cmd = ["nsys", "profile", "--trace=cuda", "--sample=none", "--cpuctxsw=none",
           "--export=sqlite", "-o", "device", "/bin/bash", "-c", 'exec "$0" <input >replay', worker]
    result = subprocess.run(cmd, cwd=folder, env=env, timeout=120, capture_output=True)
    (folder / "nsys.log").write_bytes(result.stdout + result.stderr)
    require(result.returncode == 0, (folder, result.stderr[-500:]))
    raw, reply = ((folder / f).read_bytes() for f in ("input", "reply"))
    require((folder / "replay").read_bytes() == reply + digest(raw) + digest(reply),
            "replay changed response")
    with sqlite3.connect(folder / "device.sqlite") as db:
        ops = db.execute("""
            SELECT value,gridX,blockX,k.start,k.end,k.contextId,k.streamId,k.correlationId
            FROM CUPTI_ACTIVITY_KIND_KERNEL k JOIN StringIds ON shortName=id ORDER BY k.start""").fetchall()
        copies = db.execute("""
            SELECT copyKind,bytes,start,end FROM CUPTI_ACTIVITY_KIND_MEMCPY ORDER BY start""").fetchall()
        api = db.execute("""
            SELECT value,start,end,correlationId FROM CUPTI_ACTIVITY_KIND_RUNTIME
            JOIN StringIds ON nameId=id ORDER BY start""").fetchall()
    require(len(copies) == 1 and copies[0][:2] == (1, len(raw)) and copies[0][3] <= ops[0][3], copies)
    require([k[0] for k in ops] == ["infer", "lower", "check", "declarations",
            "parallel_layout", "encode", "publish_library"] and len({k[5:7] for k in ops}) == 1, ops)
    sync, = [r for r in api if "Synchronize" in r[0]]
    launch, = [r for r in api if r[3] == ops[-1][7]]
    require(launch[2] <= sync[1], "synchronization before mapped publication")
    return dict(command=cmd, kernels=ops, copies=copies, api=api,
                report=sha((folder / "device.nsys-rep").read_bytes()))
