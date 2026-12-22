"""Fresh GX10 resolved compilation, typed control and separate diagnostic replays."""
from pathlib import Path
import json
import re
import runpy
import shutil
import struct
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-module"))
module = runpy.run_path(str(HERE.parent / "lexer-module/run.py"))
iterator = runpy.run_path(str(HERE.parent / "iterator-infer/run.py"))
infer = iterator["infer"]
itr = module["itr"]
derive = module["derive"]
lower = module["lower"]
from inputs import STOCK, FORK, invoke, require, sha, write
from image import Image

SCHEMA = "f08aef4e1a1623c06190422a037bdc8d5ad2c1147f8b6b7d77bd3f446d929556"
EDIT = ("callback(range, char.map(byte_from_char))",
        "callback(range.start + 1..range.end + 1, char.map(byte_from_char))")
OLD = "let mut chars = literal_text.chars();"
LOAN = (OLD, OLD + " let held = &mut chars; let second = &mut chars; held.next(); second.next();")


def declarations(root):
    t = time.monotonic_ns()
    report = infer.infer_check.external(root, source=HERE.parent / "iterator-infer/core.rs",
                                        reader_flags=("--cfg", "lexer_module"), schema=SCHEMA)
    raw = (root / "core.out").read_text()
    extra = re.findall(r"^external (std|core) (\d+) ", raw, re.M)
    impl, = re.findall(r"^bytes (\d+) Item u8$", raw, re.M)
    require(len(extra) == 26 and extra[0][0] == "std" and all(c == "core" for c, _ in extra[1:]), extra)
    words = [0x3158454c, int(impl), *(int(idx) for _, idx in extra)]
    trailer = struct.pack("<28I", *words) + iterator["declarations"](raw)
    report.update(setup_us=(time.monotonic_ns()-t)/1000, trailer=trailer.hex())
    return trailer, report


def project(d, args, trailer):
    start = time.monotonic_ns()
    row = lower.projection.project(d, FORK, args, "QIN4", "QIN4", extra=infer.CANONICAL)
    path = d / "QIN4.qin"
    packet = path.read_bytes() + trailer
    (d / "packet.qin").write_bytes(packet)
    row["packed_process_us"] = (time.monotonic_ns()-start)/1000
    q = Image(path)
    require(q.magic == b"QIN4" and not q.typed and len(q.bodies) == 74, path)
    row.update(input=sha(packet), size=len(packet), candidates=len(q.candidates))
    return q, row


def compile_one(d, mode, *, policy="resolved", option=None, error=0, tag=None, image=None):
    if image is None:
        image = "packet" if policy == "resolved" else "QIN5"
    return infer.worker(d, tag or (mode if policy == "resolved" else "typed-"+mode),
                        image, mode, option=option, policy=policy, bodies=module["BODIES"], error=error)


def challenge(root, d, args):
    report = dict(providers=infer.providers(d, args))
    packet = (d / "packet.qin").read_bytes()
    for name, pos in [("bytes", 1), ("call-mut", 5), ("slice", 33)]:
        altered = bytearray(packet)
        struct.pack_into("<I", altered, len(packet)-144+4*pos, 0)
        (d / (name+".qin")).write_bytes(altered)
        for mode in infer.MODES:
            tag = name+"-"+mode
            report[tag] = compile_one(d, mode, tag=tag, image=name, error=95)
    for mode in infer.MODES:
        dest = d / ("prefilled-"+mode+".o")
        _, log = invoke(d, dest.stem, [root/"resolved"/mode, d/"QIN5.qin", dest], code=2)
        require(not dest.exists() and "expected untyped QIN4" in log, log)
    return report


def validate(root, d, row, args, dep, case):
    # Both resident paths finish before the independent stock compilation.
    row["typed"] = lower.projection.project(d, FORK, args, "QIN5")
    for mode in infer.MODES:
        direct = row["typed-"+mode] = compile_one(d, mode, policy="typed")
        require(direct["sha"] == row["gpu"]["sha"], (mode, case, "typed object changed"))
    q = Image(d / "QIN5.qin")
    row["stock_rlib_us"], _ = invoke(d, "library", [STOCK, *args, "-o", d/"librustc_lexer.rlib"])
    for tool, cmd in [("gpu-reloc", ["readelf", "-rW"]), ("gpu-symbols", ["nm", "-S"])]:
        invoke(d, tool, [*cmd, d/"gpu.o"])
    row["gpu"]["symbols"] = (d/"gpu-symbols.out").read_text().splitlines()
    require({s.split()[-1] for s in row["gpu"]["symbols"] if " U " in s} == itr.tokens.IMPORTS,
            "unexpected runtime imports")
    row["instances"] = module["verify_object"](d, q, row["gpu"])
    row["clients"] = {m: module["execute"](d, dep, m, case == "original" and m == "gpu")
                      for m in ("stock", "cpu", "gpu")}
    if case == "original":
        row["traits"] = derive["execute"](d, dep, False, profile=module["PROFILE"])
    row["inventory"] = derive["inventory"](root, d, args, extra_escape_exprs=8 if case == "edited" else 0)
    bodies = [b[0] for b in q.bodies]
    raw = (root / "core.out").read_text()
    external = {(2, int(i)) for i in re.findall(r"^fn (\d+) ", raw, re.M)}
    external.update((1 if c == "std" else 2, int(i)) for c, i in
                    re.findall(r"^external (std|core) (\d+) ", raw, re.M))
    external.update(i[:2] for i in q.imports)
    targets = [call["target"] for v in lower.stock.thir(d, q).values() for call in v["calls"].values()]
    require(len(targets) == 417 and all(t in external if t[0] else t[1] in bodies for t in targets),
            set(targets)-external)
    for mode in infer.MODES:
        facts = compile_one(d, mode, tag="facts-"+mode, option="--facts")
        require(facts["sha"] == row[mode]["sha"], "diagnostic worker changed native code")
        row["compare-"+mode] = infer.infer_check.compare(d, facts, bodies)
    if case == "original":
        row["challenges"] = challenge(root, d, args)
        row["device"] = infer.profile(root, d, row["gpu"], "packet.qin", backend=module["KERNELS"][3:])


def main():
    root, dep = derive["setup"](HERE, panic="unwind", worker_subdir="resolved")
    trailer, report = declarations(root)
    typed = root / "typed"
    typed.mkdir()
    report["control"] = lower.compile_workers(typed, HERE.parent / "lexer-module/worker.cu")
    for case in ("original", "edited", "reverted", "loan"):
        d = root / case / "lexer"
        args = itr.source(d, "original", dep)
        args[args.index("-Cpanic=abort")] = "-Cpanic=unwind"
        if case == "original":
            shutil.copytree(args[0].parent, root / "src")
        args[0] = root / "src/lib.rs"
        src = args[0].with_name("unescape.rs")
        if case != "original":
            change = dict(edited=EDIT, reverted=EDIT[::-1], loan=LOAN)[case]
            itr.tokens.replace(src, *change)
        q, resolved = project(d, args, trailer)
        row = report[case] = dict(resolved=resolved, source=sha(src.read_bytes()))
        shutil.copyfile(src, d / src.name)
        for mode in infer.MODES:
            row[mode] = compile_one(d, mode, error=499 if case == "loan" else 0)
        if case == "loan":
            _, log = invoke(d, "invalid", [STOCK, *args, "--error-format=json", "--emit=metadata",
                            "-o", d / "unexpected.rmeta"], code=1)
            span = row["E0499"] = itr.tokens.native.guards.primary(log, "E0499", src)
            start, = [a for a, _, f, _ in q.files if q.text(f) == str(src)]
            for mode in infer.MODES:
                require([v-start for v in q.nodes[row[mode]["at"]][3:5]] == span, span)
            continue
        require(row["gpu"]["sha"] == row["cpu"]["sha"], "native object mismatch")
        print(case, resolved["process_us"], row["gpu"]["warm_us"], row["cpu"]["warm_us"], flush=True)
        validate(root, d, row, args, dep, case)
        if case == "original":
            row["fresh"] = infer.latency(d, args, row["gpu"]["sha"], declarations=trailer)
        write(root / "progress.json", report)
    a, b, c = [report[k] for k in ("original", "edited", "reverted")]
    for value in (lambda r: r["source"], lambda r: r["resolved"]["input"], lambda r: r["gpu"]["sha"],
                  lambda r: r["clients"]["gpu"]["stream"], lambda r: r["clients"]["gpu"]["panics"][1]):
        require(value(a) == value(c) != value(b), "edit and revert disagreed")
    write(root / "results.json", report)


if __name__ == "__main__":
    main()
