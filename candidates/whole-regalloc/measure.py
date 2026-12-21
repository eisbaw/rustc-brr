"""Measure register allocation across complete linked libraries on GX10."""
import json
from pathlib import Path
import random
import re
import resource
import shutil
import statistics
import struct
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / n) for n in ("whole-backend", "whole-memory")]
import check
import check_memory as memory
from check import UNICODE, RUSTC, WORKER, control, require, sha

SEED = 520023
MODES = ["control", "llvm", "stack", "gpu"]
FLAGS = ["--edition=2021", "-O", "-Ccodegen-units=1"]


def unicode_oracle(source):
    """The pinned package includes independent UCD interval tables in its tests."""
    src = source.parents[1]
    archive = src.parents[2] / "cache" / src.parent.name / (src.name + ".crate")
    with tarfile.open(archive) as tar:
        table = tar.extractfile(src.name + "/tests/tables/tables.rs").read().decode()
    expected = bytearray(0x110000)
    for symbol, bit in (("START", 1), ("CONTINUE", 2)):
        ranges = table.split(f"pub const XID_{symbol}:")[1].split("];")[0]
        for lo, hi in re.findall(r"\((\d+), (\d+)\)", ranges):
            for i in range(int(lo), int(hi)+1):
                expected[i] |= bit
    del expected[0xd800:0xe000]
    return bytes(expected)


def asm(path, symbol=None):
    text = control.output("objdump", "-d", path)
    if symbol:
        blocks = [b for b in text.split("\n\n") if symbol in b.split("\n")[0]]
        require(len(blocks) == 1, symbol)
        text = blocks[0]
    lines = [line for line in text.splitlines() if re.match(r"^\s*[0-9a-f]+:\s+[0-9a-f]{8}", line)]
    loads = [line for line in lines if re.search(r"\bld\w+\s", line)]
    stores = [line for line in lines if re.search(r"\bst\w+\s", line)]
    return dict(instructions=len(lines), loads=len(loads), stores=len(stores),
                sp_relative=sum("[sp" in line for line in loads+stores))


def caller_canary():
    """Uninstrumented caller holding 10 distinct sentinels across the real Rust call."""
    pairs = range(19, 30, 2)
    save = [f"stp x{i}, x{i+1}, [sp, #{8*(i-19)}]" for i in pairs]
    restore = [ins.replace("stp", "ldp") for ins in save]
    load = [f"mov x{i}, #{i+31}" for i in range(19, 29)]
    verify = [f"cmp x{i}, #{i+31}\nb.ne 2f" for i in range(19, 29)]
    asm = "\n".join([".text", ".global check_gprs", "check_gprs:", "sub sp, sp, #96",
                     *save, *load, "bl {pressure}", *verify, "mov w0, #1", "b 3f",
                     "2: mov w0, #0", "3:", *restore, "add sp, sp, #96", "ret"])
    return f'core::arch::global_asm!(r"{asm}", pressure = sym subject::pressure);\n' + (
        'extern "C" { fn check_gprs(x: u64, y: u64) -> u32; }\n')


def pressure(root):
    """Keep 18 different scalars live around a loop and a non-inlined call."""
    root.mkdir()
    source = root / "lib.rs"
    num = 18
    defs = "\n".join(f"let v{i}=(x ^ {i+1}) * {37*i+17};" for i in range(num))
    values = " ^ ".join(f"v{i}" for i in range(num))
    source.write_text(f"""#![no_std]
#[inline(never)] fn mix(x:u64, y:u64)->u64 {{ x * 17 + y }}
pub fn pressure(x:u64, mut y:u64)->u64 {{
    let pair = (0xa5a5a5a501020304_fedcba9876543210u128 ^ (x as u128)) << (x & 127);
    {defs}
    let mut z=x;
    while y > 0 {{ z=mix(z,y); y-=1; }}
    let mask = ((pair & 0x8100000000000001_0100000000000041) != 0) as u64;
    z ^ (pair as u64) ^ mask ^ {values}
}}
""")
    client = root / "main.rs"
    client.write_text(caller_canary() + """fn main() {
    for x in 0..256 {
        assert_eq!(unsafe { check_gprs(x, x % 17) }, 1);
        println!("{}", subject::pressure(x, x % 17));
    }
}
""")
    expected = bytearray()
    for x in range(256):
        z = x
        for y in range(x % 17, 0, -1):
            z = z*17+y
        for i in range(num):
            z ^= (x ^ (i+1))*(37*i+17)
        pair = (0xa5a5a5a501020304_fedcba9876543210 ^ x) << (x & 127)
        z ^= pair ^ int((pair & 0x8100000000000001_0100000000000041) != 0)
        expected += f"{z % (1<<64)}\n".encode()
    for mode in ("control", "llvm", "gpu"):
        rlib, _ = check.build(root, "pressure", source, mode, early=True)
        require(check.execute(rlib, client) == expected, mode)
    broken = root / "broken"
    broken.mkdir()
    name = check.members(rlib)[-1]
    obj = broken / name
    obj.write_bytes(memory.member(rlib))
    dis = control.output("objdump", "-dr", obj)
    (root / "native.asm").write_text(dis)
    body, = [b for b in dis.split("\n\n") if "pressure" in b.split("\n")[0] and
             "R_AARCH64_CALL26" in b]
    for reg in range(19, 29, 2):
        for op in ("stp", "ldp"):
            require(f"{op}\tx{reg}, x{reg+1}" in body, f"missing {op} for x{reg}")
    require(re.search(r"str\tx9, \[sp", body) and
            re.search(r"ldr\tx[0-9]+, \[sp", body), "missing callee preservation or spills")
    # Change an assigned input GPR's source from x0 to xzr in the object.
    hit = re.search(r"^\s*([0-9a-f]+):\s+([0-9a-f]+)\s+mov\s+x\d+, x0$", body, re.M)
    require(hit, "missing assigned input register")
    data = bytearray(obj.read_bytes())
    off = struct.unpack_from("<Q", data, 64+64+24)[0] + int(hit[1], 16)
    ins = struct.unpack_from("<I", data, off)[0]
    require(ins == int(hit[2],16) and ins & ~31 == 0xaa0003e0, hit[0])
    struct.pack_into("<I", data, off, ins | (31 << 16))
    obj.write_bytes(data)
    mutant = broken / rlib.name
    shutil.copyfile(rlib, mutant)
    subprocess.run(["ar", "rs", mutant, obj], check=True)
    require(memory.member(mutant) == data, "mutation not installed")
    actual = check.execute(mutant, client)
    wrong = sum(a != b for a,b in zip(expected.splitlines(), actual.splitlines(), strict=True))
    require(wrong, "corrupt register assignment escaped the oracle")
    return dict(cases=256, mutation_mismatches=wrong, changed=hit[0].strip(), abi_pairs=5,
                source_sha=sha(source.read_bytes()), values_sha=sha(expected))


def escape(root):
    """The callee can change v through a reference to its stack home."""
    root.mkdir()
    source = root / "lib.rs"
    source.write_text("""#![no_std]
#[inline(never)] fn bump(v:&mut u64, x:u64) { *v = *v * 17 + x; }
pub fn run(mut v:u64, x:u64) -> u64 {
    let saved = v;
    bump(&mut v, x);
    v ^ saved
}
""")
    client = root / "main.rs"
    client.write_text("""fn main() {
    for x in 0..256 {
        println!("{}", subject::run(x,x+5));
    }
}
""")
    oracle = "".join(f"{(x*17+x+5)^x}\n" for x in range(256)).encode()
    for mode in ("control", "llvm", "gpu"):
        rlib, _ = memory.build(root, "escaped", source, mode)
        exe = memory.link(rlib, client, control.RUSTC if mode == "control" else RUSTC)
        require(subprocess.check_output([exe], timeout=30) == oracle, "escaped write lost")
    require("R_AARCH64_CALL26" in control.output("readelf", "-rW", rlib), "no mutating call")
    return dict(cases=256, source_sha=sha(source.read_bytes()), values_sha=sha(oracle))


def timer(root, name):
    """Keep all stimulus construction and output outside the timed interval."""
    if name == UNICODE:
        setup = ""
        loop = """for c in char::MIN..=char::MAX {
            let c = black_box(c);
            acc += subject::is_xid_start(c) as u64 + 2 * subject::is_xid_continue(c) as u64;
        }"""
    elif name == "table":
        array = ", ".join(f"subject::step{i}" for i in range(check.EXPORTS))
        setup = f"let funcs: [fn(u64,u64)->u64; {check.EXPORTS}] = black_box([{array}]);"
        loop = """for x in 0..256 {
            for f in &funcs { acc = acc.wrapping_add(f(x, 12)); }
        }"""
    elif name == "adler2":
        setup = "let data: Vec<u8> = (0..100_001).map(|i| (i*37) as u8).collect();"
        loop = """for _ in 0..64 {
            let d = black_box(&data[1..]);
            let mut s = subject::Adler32::new();
            s.write_slice(&d[..22208]);
            s.write_slice(&d[22208..]);
            acc += s.checksum() as u64 + subject::adler32_slice(d) as u64;
        }"""
    else:
        setup = """let mut data = [1u32;32];
            let mut s = subject::State { count: 0, total: 0, tag: 0 };
            let mut half = [0u16;16];"""
        loop = """for i in 0..100_000 {
            let pair = subject::update(&mut s, black_box(&mut data), i % 32);
            acc += pair.0 as u64 + pair.1 as u64;
            acc += subject::replace(&mut half, i % 16, pair.1 as u16) as u64;
            unsafe { subject::swap_at(data.as_mut_ptr(), i % 32) };
            acc += subject::split_len(black_box(&[1,2,3]), i % 4) as u64;
        }
        acc ^= s.total;"""
    client = root / "timer.rs"
    client.write_text(f"""use std::hint::black_box;
fn main() {{
    {setup}
    let mut acc=0u64;
    let start = std::time::Instant::now();
    {loop}
    black_box(acc);
    let elapsed = start.elapsed().as_nanos();
    println!("{{acc}} {{elapsed}}");
}}
""")
    return client


def timings(binaries, modes=MODES):
    rng = random.Random(SEED)
    orders = [rng.sample(modes, len(modes)) for _ in range(5)]
    orders += [p[::-1] for p in orders]
    rng.shuffle(orders)
    expected = None
    samples = []
    for order in [modes, *orders]:
        row = {}
        for mode in order:
            value, ns = map(int, subprocess.check_output([binaries[mode]], timeout=30).split())
            if expected is None:
                expected = value
            require(value == expected and ns > 0, (mode, value, expected))
            row[mode] = ns
        samples.append(row)
    warmup = samples.pop(0)
    ratios = {}
    for mode in modes[:-1]:
        rel = [s["gpu"] / s[mode] for s in samples]
        ci = sorted(statistics.median(rng.choices(rel, k=len(rel))) for _ in range(10000))
        ratios[mode] = [statistics.median(rel), ci[250], ci[9749]]
    return dict(value=expected, warmup_ns=warmup, trials_ns=samples, gpu_ratios=ratios,
                quality=ratios["control"][2] <= 1.05 and ratios["llvm"][2] <= 1.05)


def workload(root, name, source):
    typed = name in ("adler2", "state")
    if typed:
        consumer = memory.HERE / ("adler_client.rs" if name == "adler2" else "state_client.rs")
        items, exports = (4, 3) if name == "adler2" else (6, 4)
        info = memory.compare(root, name, source, consumer, items, exports)
        elapsed = {key:v["rustc_ns"] for key,v in info["samples"].items()}
    else:
        info = check.compare(root, name, source, 2 if name == UNICODE else check.EXPORTS, early=True)
        consumer = root / "consumer.rs"
        elapsed = info["rustc_ns"]
        if name == UNICODE:
            require((root/"gpu/values").read_bytes() == unicode_oracle(source), "UCD interval oracle")
    require(info["regalloc"] == "1", info["regalloc"])
    stack = root / "stack"
    stack.mkdir()
    env = dict(check.env_for(stack, name, WORKER, early=not typed), GPU_STACK_ONLY="1")
    if typed:
        env["RUSTC_GPU_MEMORY"] = "1"
    flags = [*memory.FLAGS,"-Cpanic=abort"] if typed else FLAGS
    elapsed["stack"] = check.run(stack, [RUSTC, *flags, "--crate-name", name, "-Cembed-bitcode=no", "--crate-type=rlib",
                                          "--out-dir", stack, source], env=env)
    require("regalloc=0" in (stack / "stderr").read_text(), "stack control dispatch")
    lib = f"lib{name}.rlib"
    # Replay the exact bytes captured during the allocated build, changing
    # only the worker toggle. Require the exact stack-control ELF.
    request = (root / "record/request").read_bytes()
    replay = subprocess.run([WORKER], input=request, env=env, check=True,
                            capture_output=True, timeout=30)
    require(b"regalloc=0" in replay.stderr and replay.stdout[:-16] == memory.member(stack/lib),
            "stack control image mismatch")
    if typed:
        app = memory.link(stack/lib, consumer, RUSTC)
        output = subprocess.check_output([app], timeout=30)
    else:
        output = check.execute(stack/lib, consumer)
    require(output == (root/"gpu/values").read_bytes(), "stack control output")
    require(memory.member(stack/lib) != memory.member(root/"gpu"/lib), "identical object")
    client = timer(root, name)
    binaries, sizes = {}, {}
    for mode in MODES:
        folder = root / mode
        rustc = control.RUSTC if mode == "control" else RUSTC
        target = binaries[mode] = folder / "timer"
        subprocess.run([rustc, "--edition=2021", "-O", *(["-Cpanic=abort"] if typed else []),
                        "--extern", f"subject={folder/lib}", client, "-o", target],
                       check=True, env=check.env_for(folder), timeout=120)
        sizes[mode] = dict(archive=(folder/lib).stat().st_size, client=target.stat().st_size,
                           native=asm(folder/lib))
        if name == UNICODE and mode != "control":
            sizes[mode]["start"] = asm(folder/lib, "is_xid_start")
    return dict(check=info, rustc_ns=elapsed, sizes=sizes, time=timings(binaries),
                stack_replay_sha=sha(replay.stdout), stack_request_sha=sha(request))


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0,0))
    root = check.begin("whole-regalloc-")
    results = dict(seed=SEED, pressure=pressure(root/"pressure"), escape=escape(root/"escape"))
    for name in (UNICODE, "table", "adler2", "state"):
        folder = root / name
        if name in (UNICODE, "table"):
            folder.mkdir()
        source = {UNICODE:check.unicode_source, "table":lambda:check.stress(folder),
                  "adler2":memory.adler_source, "state":lambda:memory.HERE/"state.rs"}[name]()
        results[name] = workload(folder, name, source)
        (root / "results.json").write_text(json.dumps(results, indent=2))
        print(name, results[name]["time"]["gpu_ratios"], flush=True)


if __name__ == "__main__":
    main()
