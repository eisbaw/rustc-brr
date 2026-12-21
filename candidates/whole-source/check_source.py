"""Prove the rustc source dispatch enters the GPU before host parsing."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
HIR = HERE.parent / "whole-hir"
sys.path[:0] = [str(HIR), str(HERE.parent / "whole-instances")]
import check_hir
import check
import harden
import probe
from check import RUSTC, WORKER, control, require, sha

FLAGS = ["--crate-name=warehouse", "--crate-type=lib", "--edition=2021", "-O",
         "-Ccodegen-units=1", "--emit=obj"]
EXPORTS = {"simulate": "stock:&mut u64, days:u64, capacity:u64)->u64",
           "projection": "start:&u64, years:usize, cap:u64)->u64",
           "requested": "day:u64, shift:u64, peak:bool)->u64",
           "cycle": "inventory:u32, reserve:u32)->u32"}
PREFIX = "g09warehouse_"
TRIP = "CPU compiler entry forbidden"


def build(root, mode, src, *, gpu=True, record=False, error=None, stale=None, extra=(), timeout=120):
    folder = root / mode
    folder.mkdir()
    obj = folder / "module.o"
    command = [control.RUSTC if mode == "stock" else RUSTC, src, *FLAGS, "-o", obj, *extra]
    env = check.env_for(folder)
    if gpu:
        # Without materialization rustc exports only metadata for these small bodies.
        backend = check.capture(folder, stale) if record or stale else WORKER
        env.update(RUSTC_GPU_REQUIRE_SOURCE="1", RUSTC_GPU_SOURCE="1",
                   RUSTC_GPU_BACKEND=str(backend))
        if mode == "dead":
            env["RUSTC_GPU_BACKEND"] = "/bin/false"
    elif mode == "trip":
        env["RUSTC_GPU_REQUIRE_SOURCE"] = "1"
    else:
        command.append("-Zcross-crate-inline-threshold=never")
    start = time.monotonic_ns()
    run = subprocess.run(command, env=env, capture_output=True, timeout=timeout)
    ns = time.monotonic_ns() - start
    log = run.stderr.decode()
    (folder / "stderr").write_text(log)
    (folder / "command.json").write_text(json.dumps(list(map(str, command))))
    if error:
        require(run.returncode == 1 and error in log and not obj.exists(),
                (folder, run.returncode, log[-1000:]))
    else:
        require(run.returncode == 0 and obj.is_file(), (folder, log[-1200:]))
        require(log.count("GPU source accepted") == int(gpu), log)
    if gpu:
        require(TRIP not in log and "host full_analysis" not in log, log)
    return obj, log, ns


def receipt(folder, src):
    data = (folder / "request").read_bytes()
    reply = (folder / "reply").read_bytes()
    raw = src.read_bytes()
    expected = b"warehouse" + raw
    words = 6 + (len(expected) + 3) // 4
    require(data == struct.pack("<4s5I", b"SRC1", words, len(raw), 9, 0, 0)
            + expected.ljust(4 * (words - 6), b"\0"), "host changed source or added facts")
    require(reply[-16:] == check_hir.digest(data) + check_hir.digest(reply[:-16]),
            "unbound response")
    return data, reply


def execute(obj, client, exports, gpu):
    """Use the exact measured object as a link input in every arm."""
    folder = obj.parent
    symbols = [s.split()[-1] for s in control.output("nm", obj).splitlines() if " T " in s]
    api = []
    for name, signature in exports.items():
        if gpu:
            symbol = PREFIX + name
            require(symbol in symbols, (name, obj))
        else:
            (symbol,) = [s for s in symbols if s.endswith(f"9warehouse{len(name)}{name}")]
        api.append(f'#[link_name="{symbol}"] pub fn {name}({signature};')
    code = client.read_text().replace("fn main()", "unsafe fn invoke()")
    require("unsafe fn invoke()" in code, client)
    harness = folder / "main.rs"
    harness.write_text('mod subject {unsafe extern "Rust"{\n' + "\n".join(api) + "\n}}\n"
                       + code + "\nfn main(){unsafe{invoke()}}\n")
    binary = folder / "client"
    subprocess.run([control.RUSTC, harness, "--edition=2021", "-O",
                    f"-Clink-arg={obj}", "-o", binary], check=True, timeout=120)
    start = time.monotonic_ns()
    values = subprocess.check_output([binary], timeout=30)
    elapsed = time.monotonic_ns() - start
    (folder / "values").write_bytes(values)
    return values, dict(runtime_ns=elapsed, bytes=len(obj.read_bytes()), symbols=len(symbols),
                        object_sha=sha(obj.read_bytes()), client_bytes=binary.stat().st_size)


def compare(root, src, client, expected, exports, count):
    root.mkdir()
    stats = {}
    for mode in ("stock", "disabled", "gpu"):
        gpu = mode == "gpu"
        obj, log, elapsed = build(root, mode, src, gpu=gpu)
        values, stats[mode] = execute(obj, client, exports, gpu)
        require(values == expected, (obj, sha(values), sha(expected)))
        stats[mode]["rustc_ns"] = elapsed
    require(stats["gpu"]["symbols"] == count, stats)
    capture, log, _ = build(root, "capture", src, record=True)
    folder = capture.parent
    data, reply = receipt(folder, src)
    require(reply[:-16] == capture.read_bytes() == obj.read_bytes(), "object differs")
    (line,) = [s for s in log.splitlines() if s.startswith("GPU whole ")]
    info = dict(pair.split("=") for pair in line.split()[2:])
    require(int(info["upload"]) == len(data) and f"GPU source active={count} " in log, log)
    profile = check.profile(folder, info, early=True, memory=True, source=True)
    binary = obj.parent / "client"
    name = PREFIX + next(iter(exports))
    trap = probe.require_trap(binary, root / "probe", name)
    probe.patch(binary, root / "zero", name, trap=False)
    wrong = subprocess.check_output([root / "zero"], timeout=30)
    mismatches = sum(x != y for x, y in zip(expected.splitlines(), wrong.splitlines()))
    require(mismatches, "wrong-result mutation went undetected")
    (folder / "disassembly").write_text(control.output("objdump", "-dr", obj))
    return dict(cases=len(values.splitlines()), source=sha(src.read_bytes()), request=sha(data),
                values=sha(values), stats=stats, profile=profile, active=count, log=log,
                mutation_mismatches=mismatches, trap=trap, sanitizer=harden.replay(folder, data, reply))


def scope(root):
    src = root / "scope.rs"
    src.write_text("""// punctuation and comment tokens } fn ignored() {
pub fn entry(x:u64, p:&mut u64) -> u64 {
    let x = x + 3 * 7;
    if x > 30 { let x = x ^ 15; *p = x; }
    *p += later(x);
    *p ^ x & 255
}
fn later(x:u64)->u64 { x + (x * 2) }
""")
    client = root / "scope_client.rs"
    client.write_text("""fn main(){
        for n in 0..256 { let mut p=1; let y=subject::entry(n,&mut p); println!("{p} {y}"); }
    }""")
    lines = []
    for x in range(21, 256 + 21):
        p = (x ^ 15 if x > 30 else 1) + x * 3
        lines.append(f"{p} {p ^ x & 255}\n")
    return src, client, "".join(lines).encode(), {"entry": "x:u64,p:&mut u64)->u64"}, 2


def file_and_object_guards(root, capture):
    src = root / "probe.rs"
    src.write_bytes(b"pub fn f(){}")
    folder = root / "alias"
    folder.mkdir()
    out = folder / "module.o"
    out.symlink_to(src)
    env = dict(check.env_for(folder), RUSTC_GPU_REQUIRE_SOURCE="1", RUSTC_GPU_SOURCE="1",
               RUSTC_GPU_BACKEND=str(check.capture(folder)))
    check.run(folder, [RUSTC, src, *FLAGS, "-o", out], env=env, reject="distinct output")
    require(out.is_symlink() and src.read_bytes() == b"pub fn f(){}" and
            not (folder / "request").exists(), "source alias not rejected before dispatch")
    src.write_bytes(b" " * (256 * 1024 + 1))
    build(root, "over-limit", src, record=True, error="up to 256 KiB")
    require(not (root / "over-limit/request").exists(), "oversized source dispatched")
    fifo = root / "pipe.rs"
    os.mkfifo(fifo)
    link = root / "link.rs"
    link.symlink_to(fifo)
    for path in (fifo, link):
        build(root, path.stem, path, record=True, error="expected regular source file", timeout=3)
        require(not (root/path.stem/"request").exists(), "FIFO dispatched")

    # Use the exact input from the capture. Rebind the receipt after each ELF corruption.
    raw = (capture / "request").read_bytes()
    src.write_bytes(raw[33:33 + struct.unpack_from("<I", raw, 8)[0]])
    normal = (capture / "reply").read_bytes()[:-16]
    text_size, = struct.unpack_from("<Q", normal, 160)
    rela, n = struct.unpack_from("<QQ", normal, 64*4+24)
    sym, size = struct.unpack_from("<QQ", normal, 64*5+24)
    require(n >= 24 and size >= 48, "missing relocation witness")
    for key, offset, value in [("machine", 18, 0), ("text-flags", 136, 2),
                               ("section-size", 160, 2**64 - 1), ("section-order", 216, 0),
                               ("symbol-extent", sym+32, 2**64-1),
                               ("symbol-name", sym+24, 2**32-1),
                               ("reloc-offset", rela, text_size),
                               ("reloc-symbol", rela+8, ((size//24)<<32) | 283)]:
        obj = bytearray(normal)
        struct.pack_into("<Q", obj, offset, value)
        reply = root / (key + ".reply")
        reply.write_bytes(obj + check_hir.digest(raw) + check_hir.digest(obj))
        build(root, key, src, stale=reply, error="wrong whole crate response")
        require((root / key / "request").read_bytes() == raw, key)


def negatives(root, valid):
    file_and_object_guards(root, valid.parent)
    src = root / "bad.rs"
    failures = {}
    cases = {
        "syntax": ("pub fn f(x:u64)->u64 { x + }", 9),
        "unknown": ("pub fn f(x:u64)->u64 { g(x) }", 10),
        "scope_leak": ("pub fn f(x:u64)->u64 { if true {let z=x;} z }", 10),
        "duplicate": ("fn f(){} fn f(){}", 11),
        "uninit": ("pub fn f(c:bool)->u64{let x:u64;if c{x=1;}x}", 2),
        "move": ("pub fn f(p:&mut u64)->u64{let q=p;*q+*p}", 3),
        "overlap": ("fn f(a:&mut u64,b:&mut u64){} pub fn g(p:&mut u64){f(p,p);}", 5),
        "call": ("fn f(x:u64){} pub fn g(){f(false);}", 1),
        "shadow": ("fn f(){} pub fn g(){let f=1u64;f();}", 9),
        "keyword": ("pub fn match(){}", 9),
        "chained": ("pub fn f(x:u64)->bool{x<2<3}", 9),
        "prelude": ("pub fn f(None:u64)->u64{None}", 9),
        "nested": ("pub fn f()->u64{(1u64-1)-1}", 12),
        "underflow": ("pub fn f()->u64{0u64-1}", 12),
        "let-overflow": ("pub fn f()->u64{let x=0u64; x-1}", 12),
        "assignment": ("pub fn f()->u64{let mut x=1u64; x-=1; x-1}", 12),
        "compound": ("pub fn f()->u64{let mut x=0u64; x-=1; x}", 12),
        "branch": ("pub fn f(b:bool)->u64{let x=0u64; if b{x-1}else{0}}", 12),
        "overflow": ("pub fn f()->u64{18446744073709551616}", 12),
    }
    for key, (source, code) in cases.items():
        src.write_text(source)
        folder = root / key
        folder.mkdir()
        build(folder, "stock", src, gpu=False, error="error")
        obj, log, _ = build(folder, "gpu", src, record=True, error="device rejected")
        data, reply = receipt(obj.parent, src)
        tag, actual, offset, owner = struct.unpack("<4s3I", reply[:-16])
        require(tag == b"HIR!" and actual == code and offset <= len(source), log)
        failures[key] = dict(code=code, byte=offset, owner=owner, request_sha=sha(data))
        if key in ("syntax", "move"):
            failures[key]["sanitizer"] = harden.replay(obj.parent, data, reply)
    build(root, "trip", src, gpu=False, error=TRIP)
    build(root, "dead", src, error="whole backend failed")
    build(root, "bad-flags", src, record=True, extra=["-Cpanic=abort"], error="expected FILE")
    require(not (root / "bad-flags/request").exists(), "unexpected dispatch")
    build(root, "stale", src, stale=valid, error="wrong whole crate response")
    for key, source in {
        "reservation": "fn f(p:&mut u64,x:u64){*p=x;} pub fn g(p:&mut u64){f(p,*p);}",
        "unreachable": "pub fn f()->u64{if false {0u64-1}else{0u64}}",
    }.items():
        src.write_text(source)
        folder = root / key
        folder.mkdir()
        build(folder, "stock", src, gpu=False)
        build(folder, "gpu", src)
    for key, source in {"generic": "pub fn f<T>(x:T)->T{x}",
                        "depth": "pub fn f()->u64{" + "(" * 100 + "1" + ")" * 100 + "}",
                        "catalog": "".join(f"fn f{i}(){{}}\n" for i in range(2049)),
                        "line": "pub fn f(){}\r\n// fn ignored(){}\r\n$",
                        "macro": "pub fn f(){println!();}"}.items():
        src.write_text(source)
        build(root, key, src, record=True, error="device rejected")
    return failures


def main():
    root = check.begin("whole-source-")
    results = {"inventory": compare(root / "inventory", HIR / "inventory.rs", HIR / "client.rs",
                                    check_hir.inventory(), EXPORTS, 7)}
    results["scope"] = compare(root / "scope", *scope(root))
    results["invalid"] = negatives(root, root / "inventory/capture/reply")
    signature = "x:u64,n:usize)->u64"
    exports = {f"model_{i}": signature for i in range(check_hir.SCALE)}
    results["scale"] = compare(root / "scale", *check_hir.scale(root), exports, len(exports))
    (root / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(root / "results.json")


if __name__ == "__main__":
    main()
