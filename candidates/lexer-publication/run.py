"""Measure the checked iterator metadata contract on the pinned AArch64 pair."""
from collections import Counter
import json
import os
from pathlib import Path
import re
import runpy
from statistics import median
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
base = runpy.run_path(str(HERE.parent / "iterator-infer/run.py"))
itr, infer = base["itr"], base["infer"]
from projection import CANONICAL, Image, control, invoke, projection, require, sha, write

STOCK, FORK = itr.STOCK, itr.FORK
FLAGS = ["--edition=2015", "--crate-name=unicode_xid", "--crate-type=lib", "-O",
         "-Cpanic=abort", "-Cembed-bitcode=no", "--cfg", 'feature="default"']
XID = "_RNvNtNtCslALMaJf43wW_11unicode_xid6tables16derived_property"
SYMBOLS = [XID + "9XID_Start", XID + "12XID_Continue"]
DENY = {"typeck_root", "thir_body", "mir_built", "mir_for_ctfe", "mir_borrowck",
        "optimized_mir", "collect_and_partition_mono_items", "mir_promoted"}


def fingerprint(source):
    h = 0xcbf29ce484222325
    for b in source.read_bytes():
        h = (h ^ b) * 0x100000001b3 % 2**64
    return f"{h:016x}"


def client(root):
    # Reuse the reference field decoder and interleaving test without a
    # first_token reference. The library exports only tokenize and its types.
    fields = (HERE.parent / "lexer-token/caller.rs").read_text()
    fields = fields[fields.index("pub fn fields"):fields.index("#[cfg(not(pristine))]")]
    example = (itr.HERE / "caller.rs").read_text()
    tokens = example[example.index("fn tokens"):example.index("#[cfg(not(pristine))]")]
    src = ("use std::hint::black_box;\ntype Fields = [u64; 7];\n" + fields +
           tokens.replace("Item = Row", "Item = Fields").replace("reference::", "") +
           example[example.index("fn main()"):])
    require(all(x not in src for x in ("unsafe", "extern", "gpu_", "first_token")), src)
    (root / "client.rs").write_text(src)


def profile(d, log):
    subprocess.run([projection.query.CROX, "--minimum-duration", "0", "--dir", d], cwd=d, check=True)
    trace = json.loads((d / "chrome_profiler.json").read_text())
    queries = Counter(t["name"] for t in trace if t["cat"] == "Query")
    rows = re.findall(r"^GPU rmeta row (\d+) (\w+)$", log, re.M)
    defs = dict(re.findall(r"^GPU rmeta def (\d+) (.*)$", log, re.M))
    exports = re.findall(r"^GPU rmeta export (.*)$", log, re.M)
    counts, = re.findall(r"^GPU rmeta counts (.*)$", log, re.M)
    stats = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", counts)}
    sections = re.findall(r"^GPU rmeta section (\S+) (\d+)$", log, re.M)
    require(rows and defs and queries and sections, d)
    stats["sections"] = [(k, int(v)) for k, v in sections]
    stats["entries"] = len(rows)
    stats["defs"] = len(defs)
    stats["tables"] = Counter(name for _, name in rows)
    stats["exports"] = exports
    stats["bodies"] = [(name, defs[i]) for i, name in rows if name in
                       ("optimized_mir", "mir_for_ctfe", "trivial_const")]
    stats["queries"] = queries
    write(d / "inventory.json", stats)
    return stats


def emit(d, args, mode, env, *, trace=False, timing=False, failure=None, compiler=FORK):
    d.mkdir()
    flags = [*args, "-Zmetadata-crate-hash", "--out-dir", d,
             "--emit=metadata,link" if mode == "link" else "--emit=metadata"]
    if env:
        flags.extend(["--sysroot", control.SYSROOT])
    if trace:
        flags.extend([f"-Zself-profile={d}", "-Zself-profile-events=query-provider,query-keys"])
        env = dict(env, RUSTC_GPU_META_TRACE="1")
    if timing:
        flags.extend(["-Ztime-passes", "-Ztime-passes-format=json"])
    wall, log = invoke(d, "publish", [compiler, *flags], extra=env, code=1 if failure else 0)
    lib = d / "librustc_lexer.rlib"
    meta = d / "librustc_lexer.rmeta"
    if failure:
        require(failure in log and not lib.exists() and not meta.exists(), log[-800:])
        return failure
    require(meta.is_file() and lib.exists() == (mode == "link"), d)
    result = dict(wall_us=wall, metadata_bytes=meta.stat().st_size, rmeta=sha(meta.read_bytes()))
    if lib.exists():
        result.update(archive_bytes=lib.stat().st_size, rlib=sha(lib.read_bytes()))
    if trace:
        result["inventory"] = profile(d, log)
    if timing:
        times = [json.loads(line[6:]) for line in log.splitlines() if line.startswith("time: {")]
        result["generate_us"], = [r["time"] * 1e6 for r in times if r["pass"] == "generate_crate_metadata"]
    if "RUSTC_GPU_ITERATOR" in env:
        msg, = re.findall(r"^GPU IPB1 (.*)$", log, re.M)
        result.update({k: int(v) for k, v in re.findall(r"(\w+_us)=(\d+)", msg)})
        if trace:
            inv = result["inventory"]
            require(not (DENY & inv["queries"].keys()) and inv["queries"]["hir_crate_items"]
                    and not inv["bodies"] and not inv["allocations"], inv)
            require(inv["generic"] == inv["nongeneric"] == 1 and
                    any("args=3" in e and "str" in e and "Token" in e for e in inv["exports"]), inv["exports"])
    return result


def compile_graph(root, d, src, args, trailer):
    nonce = fingerprint(src) + fingerprint(src.with_name("cursor.rs"))
    report = projection.project(d, FORK, args, "QIN4", "QIN4", extra=CANONICAL)
    require(nonce == fingerprint(src) + fingerprint(src.with_name("cursor.rs")), "source changed")
    q = Image(d / "QIN4.qin")
    require(len(q.bodies) == 74 and not q.typed, d)
    packet = d / "packet.qin"
    original = (d / "QIN4.qin").read_bytes() + trailer
    packet.write_bytes(original)
    _, low, high, _, svh = next(c for c in q.crates if q.text(c[3]) == "unicode_xid")
    delivery = dict(LEXER_NONCE=nonce, LEXER_XID_LOW=str(low), LEXER_XID_HIGH=str(high),
                    LEXER_XID_SVH=q.text(svh))
    for mode in ("gpu", "cpu"):
        output = d / (mode + ".bundle")
        wall, _ = invoke(d, mode, [root / mode, packet, output, "12"], extra=delivery)
        row = json.loads((d / (mode + ".out")).read_text())
        require(packet.read_bytes() == original and not row["error"] and sorted(row["bodies"]) == itr.BODIES and
                row["output_bytes"] == output.stat().st_size, row)
        report[mode] = dict(row, wall_us=wall, warm_us=median(row["samples_us"][1:]))
    data = (d / "gpu.bundle").read_bytes()
    require(data == (d / "cpu.bundle").read_bytes() and data[-32:] == nonce.encode(), d)
    report.update(nonce=nonce, input=sha(packet.read_bytes()), object=sha(data[:-104]),
                  facts=struct.unpack("<18I", data[-104:-32]))
    (d / "actual.o").write_bytes(data[:-104])
    (d / "record").write_bytes(data[-104:])
    imports = control.output("nm", "-u", d / "actual.o")
    require(sorted(s.split()[-1] for s in imports.splitlines()) == sorted(SYMBOLS), imports)
    if d.parent.name == "original":
        out = d / "trace.bundle"
        invoke(d, "nsys", ["nsys", "profile", "--trace=cuda", "--sample=none",
            "--cpuctxsw=none", "--export=sqlite", "-o", d / "device",
            root / "gpu", packet, out, "1"], extra=delivery)
        require(data == out.read_bytes(), "profile changed object")
        kernels = ["mirrorSites", "loadSchema", "signatures", "inferOwners", "publishAdjustments",
                   "propagateErrors", "lowerBodies", "visit", "collect", "requests", "select",
                   "optimize", "sizeBodies", "linkObject", "encode"]
        report["profile"] = itr.lowering.check_profile(d, packet, row["terminal_bytes"], kernels)
    else:
        # Replay older HIR with today's symbol scope. Only the receipt
        # inside the native object can distinguish these equal API rows.
        old = root / "original/lexer/packet.qin"
        invoke(d, "replay", [root / "gpu", old, d / "replay.bundle", "1"], extra=delivery)
        replay = (d / "replay.bundle").read_bytes()
        require(replay[-104:] == data[-104:] and replay != data, "stale packet control")
        (d / "replay.o").write_bytes(replay[:-104])
    return report


def consume(root, d, mode, dep, nonce=None):
    lib = d / ("librustc_lexer.rlib" if mode == "link" else "librustc_lexer.rmeta")
    flags = [STOCK, *itr.FLAGS, "--extern", f"rustc_lexer={lib}", "-L", f"dependency={dep.parent}"]
    exe = d / "exe-client"
    costs = {}
    if mode == "metadata":
        costs["check_us"], _ = invoke(d, "check", [*flags, root / "client.rs", "--emit=metadata",
                                                   "-o", d / "client.rmeta"])
    else:
        costs["link_us"], _ = invoke(d, "link", [*flags, root / "client.rs", "-o", exe])
        invoke(d, "run", ["timeout", "4", exe])
        stream = (d / "run.out").read_bytes()
        costs.update(stream=sha(stream), tokens=len(stream.splitlines()) - 24)
        if nonce:
            archive = control.output("ar", "t", lib).splitlines()
            obj, = [name for name in archive if name.endswith(".o")]
            linked = subprocess.check_output(["ar", "p", lib, obj])
            require(linked == (d.parent / "lexer/actual.o").read_bytes(), archive)
            costs.update(members=archive, object=sha(linked))
            costs["traps"] = [itr.require_trap(exe, d / ("trap-" + s), s)
                              for s in ("gpu_tokenize_" + nonce, "gpu_iterator_next_" + nonce)]
    _, msg = invoke(d, "negative", [*flags, itr.HERE / "escape.rs", "--emit=metadata",
                                     "-o", d / "invalid.rmeta"], code=1)
    require("E0597" in msg and not (d / "invalid.rmeta").exists(), msg)
    return dict(costs, diagnostic="E0597")


def controls(d, args, env, original):
    results = {}
    def reject(name, changes, message):
        results[name] = emit(d / name, args, "link", dict(env, **changes), failure=message)
    reject("typeck", dict(RUSTC_GPU_ITERATOR_PROBE="typeck"), "host body type check")
    reject("mir", dict(RUSTC_GPU_ITERATOR_PROBE="mir"), "host MIR construction")
    record = (d / "lexer/record").read_bytes()
    for name, offset, message in [("capture", 52, "unsupported definition"),
                                  ("identity", 64, "dependency identity mismatch")]:
        bad = d / (name + ".record")
        data = bytearray(record)
        data[offset] ^= 1
        bad.write_bytes(data)
        reject(name, dict(RUSTC_GPU_ITERATOR=str(bad)), message)
    reject("stale", dict(RUSTC_GPU_ITERATOR=str(original / "record")), "stale source")
    reject("crossed", dict(RUSTC_GPU_BACKEND=str(original / "actual.o"),
                           RUSTC_GPU_ITERATOR_INPUT=str(original / "packet.qin")), "missing or stale native")
    reject("packet", dict(RUSTC_GPU_ITERATOR_INPUT=str(original / "packet.qin")), "IPB1 stale input")
    reject("replay", dict(RUSTC_GPU_BACKEND=str(d / "lexer/replay.o")), "IPB1 stale input")
    obj = bytearray((d / "lexer/actual.o").read_bytes())
    obj[obj.index(SYMBOLS[0].encode())] ^= 1
    (d / "wrong.o").write_bytes(obj)
    reject("import", dict(RUSTC_GPU_BACKEND=str(d / "wrong.o")), "invalid Unicode import")
    obj = bytearray((d / "lexer/actual.o").read_bytes())
    table, = struct.unpack_from("<Q", obj, 40)
    rela, = struct.unpack_from("<Q", obj, table + 4*64 + 24)
    obj[rela + 12] ^= 1
    (d / "bad-reloc.o").write_bytes(obj)
    reject("relocation", dict(RUSTC_GPU_BACKEND=str(d / "bad-reloc.o")), "invalid Unicode relocation")
    return results


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="lexer-publication-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    client(root)
    info["schema"] = infer.infer_check.external(root, source=base["HERE"] / "core.rs", schema=base["SCHEMA"])
    trailer = base["declarations"]((root / "core.out").read_text())
    info["workers"] = itr.lowering.compile_workers(root, HERE / "worker.cu")
    src = itr.unicode_source("unicode-xid", "0.2.6")
    dep = root / "libunicode_xid.rlib"
    invoke(root, "dep", [STOCK, *FLAGS, src, "-o", dep])
    symbols = control.output("nm", "-g", "--defined-only", dep).split()
    require(all(s in symbols for s in SYMBOLS), symbols)
    info["dependency"] = sha(dep.read_bytes())
    # The unmodified encoder path uses its own stage1 sysroot. No artifact
    # from that inventory is used for the pinned upstream imports.
    full = root / "full"
    full.mkdir()
    other = full / dep.name
    invoke(full, "dep", [FORK, *FLAGS, src, "-o", other])
    os.sched_setaffinity(0, {6})
    info["cpu"] = sorted(os.sched_getaffinity(0))
    write(root / "identity.json", info)
    modes = ["metadata", "link"]
    report = {}
    for case in ("original", "edited"):
        d = root / case
        args = itr.source(d / "lexer", case, dep)
        args[-1] = "--crate-type=rlib"
        if case == "original":
            complete = [a if a != f"unicode_xid={dep}" else f"unicode_xid={other}" for a in args]
            report["full"] = {m: emit(full / m, complete, m, {}, trace=True) for m in modes}
            require(report["full"]["link"]["inventory"]["queries"]["typeck_root"] == 67,
                    "incomplete positive control")
            write(root / "progress.json", report)
        row = report[case] = compile_graph(root, d / "lexer", args[0], args, trailer)
        env = dict(RUSTC_GPU_SOURCE_RLIB="rustc_lexer", RUSTC_GPU_REQUIRE_SOURCE_RLIB="1",
                   RUSTC_GPU_SOURCE_ABI=control.PIN[:9], RUSTC_GPU_BACKEND=str(d / "lexer/actual.o"),
                   RUSTC_GPU_ITERATOR_INPUT=str(d / "lexer/packet.qin"),
                   RUSTC_GPU_ITERATOR=str(d / "lexer/record"))
        if case == "edited":
            row["controls"] = controls(d, args, env, root / "original/lexer")
        for mode in modes:
            stock = d / ("stock-" + mode)
            row["stock-" + mode] = emit(stock, args, mode, {}, compiler=STOCK, timing=True)
            oracle = consume(root, stock, mode, dep)
            row["stock-" + mode].update(oracle)
            diag = d / ("trace-" + mode)
            row["trace-" + mode] = emit(diag, args, mode, env, trace=True)
            samples = [emit(d / f"{mode}-{i}", args, mode, env, timing=True) for i in range(6)]
            costs = consume(root, d / f"{mode}-5", mode, dep, row["nonce"])
            require(mode == "metadata" or costs["stream"] == oracle["stream"], costs)
            require(len({s["rmeta"] for s in samples}) == 1, "unstable publication")
            row[mode] = dict(samples=samples, client=costs, medians={
                key: median(s[key] for s in samples[1:]) for key in samples[0] if key.endswith("_us")})
            print(case, mode, row[mode]["medians"], costs.get("tokens"), flush=True)
            write(root / "progress.json", report)
    a, b = [report[tag] for tag in ("original", "edited")]
    require(a["link"]["client"]["tokens"] > b["link"]["client"]["tokens"] and
            a["object"] != b["object"] and a["nonce"] != b["nonce"], "ignored closure edit")
    write(root / "results.json", report)


if __name__ == "__main__":
    main()
