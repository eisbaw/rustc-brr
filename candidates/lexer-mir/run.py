"""Fresh GX10 QIN5 -> resident lowering. Reference data never enters the worker."""
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
from statistics import median
import subprocess
import sys
import tempfile

import stock
import verify

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "typed-declarations"))
spec = importlib.util.spec_from_file_location("projection", HERE.parent / "typed-declarations/run.py")
projection = importlib.util.module_from_spec(spec)
spec.loader.exec_module(projection)
from image import Image
from inputs import invoke, source, control, STOCK, FORK, sha, write, require


def compile_workers(root, src=HERE / "worker.cu", *, threads=False):
    opts = ["-O3", "-std=c++17", "-fno-strict-aliasing"]
    cc = dict(cpu=["g++", "-x", "c++", *opts],
              gpu=["/usr/local/cuda/bin/nvcc", "-ccbin", "/usr/bin/g++", "-arch=sm_121",
                   *opts[:2], "-Xcompiler", opts[2], "-lineinfo"])
    if threads:
        cc["cpu"].append("-pthread")
        cc["gpu"].extend(["-Xcompiler", "-pthread"])
    workers = {}
    for mode, compiler in cc.items():
        cmd = [*compiler, src, "-o", root / mode]
        env = dict(os.environ, PATH="/usr/local/cuda/bin:/usr/bin:/bin") if mode == "gpu" else None
        log = subprocess.run(cmd, env=env, capture_output=True, timeout=240)
        (root / f"{mode}.build").write_bytes(log.stdout + log.stderr)
        require(not log.returncode, log.stderr.decode()[-1500:])
        workers[mode] = dict(cmd=cmd, sha256=sha((root / mode).read_bytes()))
    return workers


def reference(folder, flags):
    cmd = [STOCK, *flags]
    invoke(folder, "stock-thir", [*cmd, "-Zunpretty=thir-tree"])
    return invoke(folder, "stock-mir", [*cmd, "-Zmir-include-spans=yes",
        "-Zdump-mir=built|ElaborateDrops", "-Zdump-mir-dir=" + str(folder / "dump"),
        "-Zdump-mir-exclude-pass-number", "-Zalways-encode-mir=yes",
        "--emit=metadata", "-o", folder / "stock.rmeta"])[0]


def profile(root, path, expected):
    out = root / "trace.bin"
    invoke(root, "nsys", ["nsys", "profile", "--trace=cuda", "--sample=none",
        "--cpuctxsw=none", "--export=sqlite", "-o", root / "device",
        root / "gpu", path, out, "1"])
    trace = verify.Module(out)
    require(expected.payload == trace.payload, "lowering changed in profile")
    return check_profile(root, path, out.stat().st_size, ["mirrorSites", "resolvePlaces", "lowerBodies"])


def check_profile(root, path, terminal_bytes, names):
    with sqlite3.connect(f"file:{root}/device.sqlite?mode=ro", uri=True) as db:
        ops = db.execute("""
            SELECT value,gridX,blockX,k.start,k.end,k.contextId,k.streamId,k.correlationId
            FROM CUPTI_ACTIVITY_KIND_KERNEL k JOIN StringIds ON shortName=id ORDER BY k.start""").fetchall()
        copies = db.execute("""
            SELECT copyKind,bytes,start,end FROM CUPTI_ACTIVITY_KIND_MEMCPY ORDER BY start""").fetchall()
        api = db.execute("""
            SELECT value,start,end,correlationId FROM CUPTI_ACTIVITY_KIND_RUNTIME
            JOIN StringIds ON nameId=id ORDER BY start""").fetchall()
    require([k[0] for k in ops] == names and len({k[5:7] for k in ops}) == 1, ops)
    require(len(copies) == 2 and copies[0][:2] == (1, path.stat().st_size)
            and copies[0][3] <= ops[0][3] and copies[1][:2] == (2, terminal_bytes)
            and copies[1][2] >= ops[-1][4], copies)
    launch, = [r for r in api if r[3] == ops[-1][-1]]
    require(all(t >= launch[1] for n, t, _, _ in api if "Synchronize" in n), "intermediate sync")
    return dict(kernels=ops, copies=copies, api=api, trace=sha((root / "device.nsys-rep").read_bytes()),
                kernel_us=sum(k[4] - k[3] for k in ops) / 1000)


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="lexer-mir-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    info["workers"] = compile_workers(root)
    write(root / "identity.json", info)
    folder = root / "lexer"
    folder.mkdir()
    flags = source(folder)
    report = dict(lexer=sha(flags[0].read_bytes()), dep=sha((folder / "libunicode_xid.rmeta").read_bytes()),
                  projection=projection.project(folder, FORK, flags, "QIN5"))
    path = folder / "QIN5.qin"
    report["input"] = sha(path.read_bytes())
    image = Image(path)
    modules = {}
    for mode in ("cpu", "gpu"):
        out = root / (mode + ".bin")
        wall, _ = invoke(root, mode, [root / mode, path, out, "12"])
        row = report[mode] = json.loads((root / (mode + ".out")).read_text())
        module = modules[mode] = verify.Module(out)
        row.update(wall_us=wall, warm_us=median(row["samples_us"][1:]), sha=sha(module.payload))
        require(len(row["samples_us"]) == 12, mode)
        print(mode, row, flush=True)
    require(modules["cpu"].payload == modules["gpu"].payload, "CPU/GPU mismatch")
    report["device"] = profile(root, path, modules["gpu"])
    report["stock_oracle_us"] = reference(folder, flags)
    ref = stock.collect(folder, image)
    write(root / "oracle.json", ref)
    report.update(verify.compare(modules["gpu"], image, ref, stock.variants(folder)))
    write(root / "results.json", report)
    result = report["summary"]
    print(result, report["overlap"]["peak"], flush=True)
    require([result[k] for k in ("lowered", "expressions", "calls", "constructors", "branches",
                                 "bindings", "closures", "copy", "move")]
            == [74, 2190, 417, 31, 125, 306, 7, 161, 20], result)
    require(report["overlap"]["peak"] > 1 and report["owners"][40]["function"]["lanes"] > 1,
            "no parallel progress")
    require(not (result["issues"] or result["built_differences"] or result["ElaborateDrops_differences"]),
            "see per-owner discrepancies in results.json")


if __name__ == "__main__":
    main()
