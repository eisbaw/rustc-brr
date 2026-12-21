"""Whole-rlib correctness gates on GX10. Retain requests and seeds on failure."""
from array import array
import json
from pathlib import Path
import random
import subprocess
import sys

import check
from check import RUSTC, WORKER, require, sha

SEED = 520023
LIB = "stress"
FLAGS = ["--edition=2021", "-O", "-Cpanic=abort", "-Ccodegen-units=1",
         "-Zcross-crate-inline-threshold=never"]


def fixture(root, memory):
    """Emit 64 distinct functions and a helper. Each result has a Python oracle."""
    rng = random.Random(SEED)
    constants = [rng.randrange(1, 65536) for _ in range(64)]
    values = [0, 1, 63, 64, 65, 127, 128, 255] + [rng.getrandbits(16) for _ in range(56)]
    source = root / "lib.rs"
    client = root / "main.rs"
    helper = """
#[inline(never)]
fn step(x:u16, delta:u8, flag:bool)->u16 {
    if flag { x + (delta as u16) } else { x ^ (delta as u16) }
}
"""
    if memory:
        helper = """
#[inline(never)]
fn step(v:&mut [u16], i:usize, delta:u8) {
    v[i] += delta as u16;
}
"""
    funcs = ["#![no_std]", helper]
    pointers = ",".join(f"subject::f{i}" for i in range(len(constants)))
    args = ("""let mut a = [_k, x, 0];
                let result = f(&mut a, x as u8);
                println!("{} {} {} {}", result, a[0], a[1], a[2]);""" if memory else
            """println!("{}", f(x, x as u8, (x as usize + i) % 2 != 0));""")
    client.write_text(f"""
fn main() {{
    for (i, f) in std::hint::black_box([{pointers}]).into_iter().enumerate() {{
        let _k: u16 = {constants}[i];
        for x in {values} {{
            {args}
        }}
    }}
}}
""")
    expected = bytearray()
    for i, k in enumerate(constants):
        if memory:
            funcs.append(f"""
pub fn f{i}(v:&mut [u16], d:u8)->u16 {{
    let mut i=0;
    while i < v.len() {{
        step(v,i,d);
        i+=1;
    }}
    v[1] ^ {k}
}}
""")
        else:
            funcs.append(f"""
pub fn f{i}(x:u16, d:u8, odd:bool)->u16 {{
    let mut y=x;
    let mut n=d & 7;
    while n > 0 {{
        y=step(y,d,odd);
        n-=1;
    }}
    let wide=(0xd34101aa80000001_fefecdcdebcd0001u128 ^ x as u128) << d;
    y ^ (((wide & (1u128 << {127-i}) != 0) as u16) * {k})
}}
""")
        for x in values:
            d = x & 255
            if memory:
                y = (x + d) & 65535
                expected.extend(f"{y ^ k} {(k+d)&65535} {y} {d}\n".encode())
            else:
                odd = (x + i) % 2
                y = x
                for _ in range(d & 7):
                    y = ((y + d) if odd else (y ^ d)) & 65535
                wide = (0xd34101aa80000001_fefecdcdebcd0001 ^ x) << (d & 127)
                if wide & (1 << (127-i)):
                    y ^= k
                expected.extend(f"{y}\n".encode())
    source.write_text("\n".join(funcs))
    (root / "expected").write_bytes(expected)
    return source, client, expected


def reject_options(root, env):
    probe = root / "probe.rs"
    probe.write_text("#![no_std]\npub fn inc(x:u64)->u64{x+1}")
    tests = [
        ("-Zsanitizer=address",), ("-Zstack-protector=all",), ("-Zinstrument-mcount",),
        ("-Zemit-stack-sizes",), ("-Zcodegen-emit-retag",), ("-Zpatchable-function-entry=2",),
        ("-Cprofile-generate", "-Zno-profiler-runtime"), ("-Cinstrument-coverage", "-Zno-profiler-runtime"),
        ("-Ctarget-feature=+strict-align",), ("-Cno-prepopulate-passes",), ("-Zinline-llvm=no",), ("-Zthinlto=yes",),
        ("-Zllvm-module-flag=qa:u32:1:error",), ("-Zverify-llvm-ir",),
        ("-Cllvm-args=-inline-threshold=1",), ("-Cembed-bitcode=yes",),
        ("-Cpasses=instcombine",), ("-Cforce-frame-pointers=yes",), ("-Cforce-unwind-tables=yes",),
    ]
    for i, flags in enumerate(tests):
        folder = root / f"option-{i}"
        folder.mkdir()
        err = "default frame options" if flags[0].startswith("-Cforce-") else "whole backend does not support"
        check.run(folder, [RUSTC, *FLAGS, "--crate-name", LIB, "-Cembed-bitcode=no", "--crate-type=rlib",
                           "--out-dir", folder, probe, *flags],
                  env=dict(env, RUSTC_GPU_BACKEND=str(check.capture(folder))), reject=err)
        require(not (folder / "request").exists() and not list(folder.glob("*.rlib")), flags)
    for label, flags, reason in [
        ("default-bitcode", [], "embedded bitcode"),
        ("wrong-target", ["--target=aarch64-wrs-vxworks"], "builtin AArch64 GNU/Linux"),
        ("wrong-abi", ["-Zllvm-target-feature=+strict-align"], "ABI mismatch"),
        ("plugin", ["-Clinker-plugin-lto"], "linker-plugin LTO"),
        ("thin", ["-Clto=thin"], "no cross-crate LTO"),
        ("fat", ["-Clto=fat"], "no cross-crate LTO"),
    ]:
        folder = root / label
        folder.mkdir()
        check.run(folder, [RUSTC, *FLAGS, "--crate-name", LIB, "--crate-type=rlib",
                           "--out-dir", folder, probe, *flags],
                  env=check.env_for(folder, LIB, check.capture(folder)), reject=reason)
        require(not (folder / "request").exists() and not list(folder.glob("*.rlib")), label)
    mixed = root / "mixed"
    mixed.mkdir()
    check.run(mixed, [RUSTC, *FLAGS, "--crate-name", LIB, "-Cembed-bitcode=no", "--crate-type=rlib",
                      "--out-dir", mixed, probe],
              env=dict(env, RUSTC_GPU_MEMORY="1", RUSTC_GPU_OPTIMIZE="1"),
              reject="without RUSTC_GPU_OPTIMIZE")
    require(not list(mixed.glob("*.rlib")), "incompatible modes enabled")
    return tests


def malformed(root, data, memory):
    """Mutate actual compiler words. No invalid response may reach object publication."""
    words = array("I", data)
    funcs = [i for i in range(6, 6 + 12 * words[2], 12) if words[i] == 1]
    require(len(funcs) == 65, "incomplete mono inventory")
    ops = [(i, pc) for i in funcs for pc in
           range(words[i + 4], words[i + 4] + words[i + 5] * 20, 20)]
    cases = {"truncated": data[:-1], "trailing": data + b"x", "short": data[:20]}

    def change(name, *edits):
        buf = words[:]
        for offset, value in edits:
            buf[offset] = value
        cases[name] = buf.tobytes()

    change("over-limit", (1, 16 * 1024 * 1024 + 1))
    change("empty", (2, 0))
    change("too-many", (2, 8193))
    change("bad-name", (funcs[0] + 2, 0xffffffff))
    change("too-many-locals", (funcs[0] + 7, 1025 if memory else 251))
    _, call = next((i, j) for i, j in ops if words[j] == 21)
    callee = 6 + 12 * words[call + 4]
    types = words[callee + 11]
    change("bad-call", (call + 4, words[2]))
    change("bad-callee-layout", (callee + 11, 0xffffffff))
    if memory:
        change("oversize", (call + 5, 9), (call + 9, 512))
        change("bad-slice", (call + 9, 8))
        change("bad-pair", (types + 1, 0xff080810))
        change("missing-pair", (types + 1, 0x00080810))
        change("underfilled-pair", (types + 1, 0x44040810))
        _, check_pc = next((i, j) for i, j in ops if words[j] == 22)
        change("bad-panic", (check_pc + 2, words[2]))
    else:
        change("arg-width", (types + 1, 8))
        change("arg-wide", (types + 1, 128))
        change("return-wide", (types, 128))
        _, shift = next((i, j) for i, j in ops if words[j] == 10 and words[j + 3] == 128)
        change("wide-shr", (shift, 11))
        change("wrong-width", (shift + 3, 32))
    errors = {}
    for label, blob in cases.items():
        p = subprocess.run([WORKER], input=blob, capture_output=True, timeout=30)
        require(p.returncode == 1 and not p.stdout and p.stderr.startswith(b"whole backend: "),
                (label, p.returncode, p.stderr))
        errors[label] = p.stderr.decode().strip()
    if memory:
        require("oversized memory operand" in errors["oversize"], errors)
        require("bad register ABI" in errors["missing-pair"], errors)
    else:
        require("bad call parameter ABI" in errors["arg-width"], errors)
    return errors


def replay(root, data, reply, *, mask=None):
    logs = {}
    for tool in ("parallel", "serial", "memcheck", "synccheck", "racecheck"):
        env = check.env_for(root)
        if mask is not None:
            env['GPU_SSA_MASK'] = str(mask)
        cmd = [WORKER]
        if tool == "serial":
            env["GPU_SERIAL_PLAN"] = "1"
        elif tool != "parallel":
            log = root / f"{tool}.log"
            cmd = ["compute-sanitizer", "--tool", tool, "--error-exitcode", "42",
                   "--log-file", log, WORKER]
            logs[tool] = log
        p = subprocess.run(cmd, input=data, capture_output=True, timeout=120, env=env)
        require(p.returncode == 0 and p.stdout == reply, (tool, p.returncode, p.stderr))
        threads = 1 if tool == "serial" else 128
        require(f"plan_threads={threads} " in p.stderr.decode(), tool)
    for tool, log in logs.items():
        marker = "RACECHECK SUMMARY: 0 hazards" if tool == "racecheck" else "ERROR SUMMARY: 0 errors"
        require(marker in log.read_text(), f"missing sanitizer summary {log}")
    return {k: sha(v.read_bytes()) for k, v in logs.items()}


def gate(root, version):
    root.mkdir()
    memory = version == 3
    source, client, expected = fixture(root, memory)
    for name in ("control", "llvm", "record"):
        folder = root / name
        folder.mkdir()
        rustc = check.control.RUSTC if name == "control" else RUSTC
        worker = check.capture(folder) if name == "record" else "llvm" if name == "llvm" else None
        env = check.env_for(folder, LIB, worker, early=version == 2)
        if worker and memory:
            env["RUSTC_GPU_MEMORY"] = "1"
        cmd = [rustc, *FLAGS, "--crate-name", LIB, "-Cembed-bitcode=no", "--crate-type=rlib", "--out-dir", folder, source]
        check.run(folder, cmd, env=env)
        rlib = folder / f"lib{LIB}.rlib"
        exe = folder / "client"
        subprocess.run([rustc, *FLAGS, client, "--extern", f"subject={rlib}", "-o", exe],
                       env=check.env_for(folder), check=True, timeout=180)
        values = subprocess.check_output([exe], timeout=30)
        (folder / "values").write_bytes(values)
        require(values == expected, f"wrong result {folder}")
    request = (folder / "request").read_bytes()
    reply = (folder / "reply").read_bytes()
    require(request[:4] == f"GPU{version}".encode(), "wrong mode")
    objects = [n for n in check.members(rlib) if n.endswith(".o")]
    require(len(objects) == 1 and objects[0].endswith(".resident_gpu.rcgu.o")
            and subprocess.check_output(["ar", "p", rlib, objects[0]]) == reply[:-16],
            "archive mismatch")
    # Keep the exported names unchanged while mutating the source.
    stale = root / "stale"
    stale.mkdir()
    source2 = stale / "lib.rs"
    source2.write_text(source.read_text().replace("delta as u16", "7u16"))
    check.run(stale, [*cmd[:-2], stale, source2],
              env=dict(env, RUSTC_GPU_BACKEND=str(check.capture(stale, folder / "reply"))),
              reject="wrong whole crate response")
    require((stale / "request").read_bytes() != request and not list(stale.glob("*.rlib")),
            "stale worker bypass")
    return dict(seed=SEED, source=sha(source.read_bytes()), values=sha(expected),
                cases=len(expected.splitlines()), request=sha(request), reply=sha(reply),
                errors=malformed(root, request, memory), options=reject_options(root, env),
                sanitizer=replay(root, request, reply))


def fragment_limits(root):
    """Run real writes to the GPU7 word and relocation buffers under memcheck."""
    binary = root/"capacity"
    subprocess.run(["/usr/local/cuda/bin/nvcc", "-ccbin", "/usr/bin/g++", "-arch=sm_121",
                    "-O2", "-std=c++17", "-lineinfo", Path(__file__).with_name("capacity.cu"),
                    "-o", binary], check=True, timeout=120,
                   env=dict(check.env_for(root), PATH="/usr/local/cuda/bin:/usr/bin:/bin"))
    log = root/"capacity.log"
    subprocess.run(["compute-sanitizer", "--tool", "memcheck", "--error-exitcode", "42",
                    "--log-file", log, binary], check=True, timeout=90, env=check.env_for(root))
    require("ERROR SUMMARY: 0 errors" in log.read_text(), "missing fragment memcheck")


def main():
    require(sys.byteorder == "little" and array("I").itemsize == 4, "expected little-endian u32")
    root = check.begin("whole-gate-")
    fragment_limits(root)
    results = {}
    for v in (1, 2, 3):
        results[v] = gate(root / f"gpu{v}", v)
        (root / "results.json").write_text(json.dumps(results, indent=2))
        print("PASS", v, flush=True)


if __name__ == "__main__":
    main()
