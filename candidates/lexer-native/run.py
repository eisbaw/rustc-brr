"""Fresh GX10 projections, native objects and independent stock executables."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
from statistics import median
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-mir"))
spec = importlib.util.spec_from_file_location("lowering", HERE.parent / "lexer-mir/run.py")
lowering = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lowering)
from inputs import invoke, write, STOCK, FORK, require, control, sha, FLAGS, unicode_source
from image import Image
import guards
sys.path.insert(0, str(HERE.parent / "whole-instances"))
from probe import require_trap

BODIES = [22, 23, 37, 38, 39, 40, 41, 42, 50]
KERNELS = ["mirrorSites", "resolvePlaces", "lowerBodies", "visit", "requests", "select",
           "sizeBodies", "linkObject", "encode"]


def prepare(d, case):
    d.mkdir(parents=True)
    dep = d / "libunicode_xid.rlib"
    invoke(d, "stock-dep", [STOCK, "--edition=2015", "--crate-name=unicode_xid", "--crate-type=lib",
           "-O", "-Cpanic=abort", "-Cembed-bitcode=no", "--cfg", 'feature="default"',
           unicode_source("unicode-xid", "0.2.6"), "-o", dep])
    flags = [unicode_source("rustc_lexer", "0.1.0"), "--crate-name=rustc_lexer",
             "--edition=2018", *FLAGS[1:], "--extern", f"unicode_xid={dep}", "--crate-type=lib"]
    if case != "original":
        flags[0] = shutil.copytree(flags[0].parent, d.parent / "src") / "lib.rs"
        p = flags[0].with_name("unescape.rs")
        raw = p.read_text()
        if case == "edited":
            old, new = r"'n' => '\n',", "'n' => 'N',"
            require(raw.count(old) == 1, p)
        else:
            old = "let mut chars = literal_text.chars();"
            new = old + " let held = &mut chars; let second = &mut chars; held.next(); second.next();"
            require(old in raw, p)
        p.write_text(raw.replace(old, new, 1))
    row = dict(dep=sha(dep.read_bytes()), source=sha(flags[0].with_name("unescape.rs").read_bytes()),
               projection=lowering.projection.project(d, FORK, flags, "QIN5"),
               image=sha((d / "QIN5.qin").read_bytes()))
    if case == "loan":
        _, log = invoke(d, "invalid", [STOCK, *flags, "--emit=metadata", "--error-format=json",
                        "-o", d / "stock.rmeta"], code=1)
        row["E0499"] = guards.primary(log, "E0499", flags[0].with_name("unescape.rs"))
        return row
    lib = d / "librustc_lexer.rlib"
    row["full_stock_rlib_us"], _ = invoke(d, "library", [STOCK, *flags, "-o", lib])
    row["stock"] = execute(d, "stock", ["--cfg", "pristine", "--extern", f"rustc_lexer={lib}",
                                       "-L", f"dependency={d}"])
    return row


def execute(d, mode, flags):
    exe = d / ("exe-" + mode)
    link, _ = invoke(d, mode + "-link", [STOCK, *FLAGS, HERE / "caller.rs", *flags, "-o", exe])
    invoke(d, mode + "-run", [exe])
    result = (d / (mode + "-run.out")).read_text().splitlines()
    require(len(result) == 40, result)
    times = []
    for i in range(6):
        tag = f"{mode}-runtime-{i}"
        times.append(invoke(d, tag, [exe, "2047"])[0])
        checksum = (d / (tag + ".out")).read_text()
        require(checksum.strip().isdigit() and int(checksum) and
                checksum == (d / "stock-runtime-0.out").read_text(), checksum)
    return dict(result=result, checksum=checksum.strip(), link_us=link, runtime_us=times,
                median_us=median(times[1:]), executable=sha(exe.read_bytes()))


def compile_graph(d, mode, option="", error=0):
    path = d / "QIN5.qin"
    name = mode + option
    obj = d / (name + ".o")
    reps = 1 if error else 12
    cmd = [d.parents[1] / mode, path, obj, str(reps)]
    wall, _ = invoke(d, name, [*cmd, *([option] if option else [])], code=int(bool(error)))
    row = json.loads((d / (name + ".out")).read_text())
    row.update(wall_us=wall)
    require(row["error"] == error and obj.exists() == (not error)
            and len(row["samples_us"]) == reps and row["upload_bytes"] == path.stat().st_size, row)
    if error:
        require(row["output_bytes"] == 0, row)
        if error == 499:
            im = Image(path)
            start, = [a for a, _, f, _ in im.files if im.text(f).endswith("/unescape.rs")]
            row["E0499"] = [v - start for v in im.nodes[row["at"]][3:5]]
        return row
    require(sorted(row["bodies"]) == BODIES and obj.stat().st_size == row["output_bytes"], row)
    invoke(d, mode + "-imports", ["nm", "-u", obj])
    require(not (d / (mode + "-imports.out")).read_bytes(), "unexpected runtime import")
    invoke(d, mode + "-symbols", ["nm", "-S", obj])
    symbols = (d / (mode + "-symbols.out")).read_text().splitlines()
    require(len(symbols) == len(BODIES) and all(" T gpu_" in s for s in symbols), symbols)
    cold = d / ("cold-" + name + ".o")
    row["cold_wall_us"], _ = invoke(d, "cold-" + name, [cmd[0], path, cold, "1"])
    require(obj.read_bytes() == cold.read_bytes(), "changed one-shot object")
    row["cold"] = json.loads((d / ("cold-" + name + ".out")).read_text())
    row.update(sha=sha(obj.read_bytes()), warm_us=median(row["samples_us"][1:]), symbols=symbols)
    print(d.parent.name, mode, row, flush=True)
    row["client"] = execute(d, mode, [f"-Clink-arg={obj}"])
    if mode == "gpu":
        row["traps"] = [require_trap(d / "exe-gpu", d / ("trap-" + s), s)
                        for s in (line.split()[-1] for line in symbols)]
    return row


def profile(root, d, row, kernels=KERNELS):
    out = root / "trace.o"
    path = d / "QIN5.qin"
    invoke(root, "nsys", ["nsys", "profile", "--trace=cuda", "--sample=none",
        "--cpuctxsw=none", "--export=sqlite", "-o", root / "device",
        root / "gpu", path, out, "1"])
    require(sha(out.read_bytes()) == row["sha"], "changed traced object")
    return lowering.check_profile(root, path, row["terminal_bytes"], kernels)


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="lexer-native-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    info["workers"] = lowering.compile_workers(root, HERE / "worker.cu")
    os.sched_setaffinity(0, {6})
    info["cpu"] = sorted(os.sched_getaffinity(0))
    write(root / "identity.json", info)
    report = {}
    for case in ("original", "edited", "loan"):
        d = root / case / "lexer"
        row = report[case] = prepare(d, case)
        for mode in ("cpu", "gpu"):
            if case == "loan":
                result = row[mode] = compile_graph(d, mode, error=499)
                require(result["E0499"] == row["E0499"], row)
                continue
            result = row[mode] = compile_graph(d, mode)
            require(result["client"]["result"] == row["stock"]["result"], row)
            if case == "original":
                row[mode + "_missing"] = compile_graph(d, mode, "--missing", 404)
                row[mode + "_all"] = compile_graph(d, mode, "--all", 95)
        if case != "loan":
            require(row["cpu"]["sha"] == row["gpu"]["sha"], "matched workers differ")
        write(root / "progress.json", report)
    a, b = report["original"], report["edited"]
    changes = [(x, y) for x, y in zip(a["stock"]["result"], b["stock"]["result"]) if x != y]
    require(changes == [("10 0", "78 0")] and a["gpu"]["sha"] != b["gpu"]["sha"]
            and a["stock"]["checksum"] != b["stock"]["checksum"], changes)
    stale = root / "wrong-core/lexer"
    stale.mkdir(parents=True)
    path = stale / "QIN5.qin"
    shutil.copyfile(root / "original/lexer/QIN5.qin", path)
    guards.distort_core(path)
    for mode in ("cpu", "gpu"):
        row = report["wrong-core-" + mode] = compile_graph(stale, mode, error=95)
        require(not row["bodies"], row)
    report["device"] = profile(root, root / "original/lexer", a["gpu"])
    report["cursor"] = guards.check(root)
    write(root / "results.json", report)
    print("verified", changes, "kernel µs", report["device"]["kernel_us"])


if __name__ == "__main__":
    main()
