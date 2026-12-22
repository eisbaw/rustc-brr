"""TASK-080. Compare device schedules and the indexed host on identical fresh QIN images."""
import json
import os
from pathlib import Path
import random
import re
from statistics import median
import struct
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "whole-backend"))
from check import RUSTC as FORK, control, require, sha, unicode_source

POLICIES = {"resolved": "RUSTC_GPU_QUERY_SYNTAX", "typed": "RUSTC_GPU_QUERY_TYPED"}
SCHEDULES = ["cpu", "gpu", "parallel"]
FLAGS = ["-O", "-Cpanic=abort", "-Ccodegen-units=1", "-Cembed-bitcode=no"]
IMPORTS = {"identifier", "reverse", "rustc_lexer"}
REFUSALS = {"duplicate", "rustc_lexer"}


def write(path, data):
    path.write_text(json.dumps(data, default=str, indent=2) + "\n")


def invoke(folder, tag, cmd, *, extra=None, expected=0):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("RUSTC", "GPU_"))}
    env.update(extra or {})
    start = time.monotonic_ns()
    run = subprocess.run(cmd, capture_output=True, timeout=120, env=env)
    us = (time.monotonic_ns() - start) / 1000
    (folder / f"{tag}.err").write_bytes(run.stderr)
    (folder / f"{tag}.out").write_bytes(run.stdout)
    write(folder / f"{tag}.json", dict(command=cmd, extra=extra, wall_us=us, exit=run.returncode))
    require(run.returncode == expected, f"{folder}/{tag} exit {run.returncode}: {run.stderr[-2000:]}")
    return us


def setup():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="parallel-object-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    info["workers"] = {}
    for mode in POLICIES:
        worker = root / mode
        flags = ["-DTYPED_HIR"] if mode == "typed" else []
        cmd = ["/usr/local/cuda/bin/nvcc", "-ccbin", "/usr/bin/g++", "-arch=sm_121", "-O3",
               "-std=c++17", *flags, HERE.parent / "resident-analysis/worker.cu", "-o", worker]
        invoke(root, f"build-{mode}", cmd, extra={"PATH": "/usr/local/cuda/bin:/usr/bin:/bin"})
        info["workers"][mode] = dict(command=cmd, sha256=sha(worker.read_bytes()))
    write(root / "identity.json", info)
    return root


def dependencies(root):
    """The fork materializes both inline methods using LLVM before collecting any QIN."""
    dep = unicode_source("unicode-xid", "0.2.6")
    result = {}
    for name, compiler in [("stock", control.RUSTC), ("fork", FORK)]:
        path = root / f"libunicode_xid_{name}.rlib"
        extra = {} if name == "stock" else dict(RUSTC_GPU_WHOLE="unicode_xid", RUSTC_GPU_INSTANCES="1",
                                                RUSTC_GPU_BACKEND="llvm")
        cmd = [compiler, "--edition=2015", "--crate-type=rlib", "--crate-name=unicode_xid",
               *FLAGS, "--cfg", 'feature="default"', "-o", path, dep]
        us = invoke(root, f"xid-{name}", cmd, extra=extra)
        result[name] = dict(sha256=sha(path.read_bytes()), path=path, build_us=us)
    return result


def fixture(folder, lexer):
    """Generate the D-8d309fcb scaling sources and an additional reversed import order."""
    name = folder.name
    folder.mkdir()
    path = folder / "lib.rs"
    if name == "rustc_lexer":
        return lexer, 74
    if name == "duplicate":
        path.write_text("pub mod a {pub fn same(x:u64)->u64{x}}\npub mod b {pub fn same(x:u64)->u64{x}}\n")
        return path, 2
    if name in IMPORTS:
        src = lexer.read_text()
        start = src.index("pub fn is_id_start(")
        split = src.index("pub fn is_id_continue(")
        end = src.index("\n}", split) + 2
        if name == "reverse":
            path.write_text(src[split:end] + "\n" + src[start:src.index("\n}", start) + 2] + "\n")
        else:
            path.write_text(src[start:end] + "\n")
        return path, 2
    count = int(name)
    path.write_text("".join(
        f"pub fn mix_{i:03d}(a:u64,b:u64)->u64{{if a<b{{(a^b)+{i}u64}}else{{a*{i}u64+b}}}}\n"
        for i in range(1, count + 1)))
    return path, count


def compile_inputs(folder, source, count, deps, *, imports):
    flags = [source, "--crate-name", "lib", "--edition=2018", "--crate-type=rlib", "--emit=obj",
             "-Zcross-crate-inline-threshold=never", "-Csymbol-mangling-version=v0", *FLAGS]

    def dep(name):
        return ["--extern", f"unicode_xid={deps[name]['path']}"] if imports else []

    stock = folder / "stock.o"
    us = invoke(folder, "stock", [control.RUSTC, *flags, *dep("stock"), "-o", stock])
    result = dict(source=sha(source.read_bytes()), stock_us=us, stock_bytes=stock.stat().st_size,
                  stock_sha256=sha(stock.read_bytes()), bodies=count)
    for mode, policy in POLICIES.items():
        raw = folder / f"{mode}.qin"
        extra = {policy: "1", "RUSTC_GPU_QUERY_INPUT": str(raw)}
        if imports:
            extra["RUSTC_GPU_QUERY_IMPORT"] = "unicode_xid"
            sysroot = FORK.parents[1]
        else:
            extra["RUSTC_GPU_SOURCE_ABI"] = control.PIN[:9]
            sysroot = control.SYSROOT
        forbidden = folder / "forbidden.o"
        cmd = [FORK, *flags, *dep("fork"), "--sysroot", sysroot, "-o", forbidden]
        us = invoke(folder, mode, cmd, extra=extra)
        magic, *counts = struct.unpack_from("<4s10I", raw.read_bytes())
        require(not forbidden.exists() and magic == (b"QIN3" if mode == "typed" else b"QIN2")
                and counts[3] == count and counts[9] == 2 * imports, (folder, magic, counts))
        log = (folder / f"{mode}.err").read_text()
        prepare, = re.findall(r"QIN1 bytes=\d+ prepare_us=(\d+)", log)
        result[mode] = dict(pack_us=us, prepare_us=int(prepare), qin=sha(raw.read_bytes()),
                            qin_bytes=raw.stat().st_size)
    return result


def execute(folder, tag, obj, count, deps):
    """Call every symbol via its actual link name from a stock-compiled Rust caller."""
    invoke(folder, tag + "-nm", ["nm", "--defined-only", obj])
    defs = re.findall(r" T (\S+)", (folder / f"{tag}-nm.out").read_text())
    require(len(defs) == count, (tag, defs))
    if folder.name in IMPORTS:
        names = ["is_id_start", "is_id_continue"]
        code = """extern "Rust"{fn is_id_start(c:char)->bool; fn is_id_continue(c:char)->bool;}
fn main() {
    let flags:Vec<_> = (char::MIN..=char::MAX).map(|c| unsafe {
        is_id_start(c) as u8 | ((is_id_continue(c) as u8)<<1)
    }).collect();
    std::io::Write::write_all(&mut std::io::stdout(), &flags).unwrap();
}"""
        lib = deps["stock" if tag == "stock" else "fork"]["path"]
        extra = [f"-Clink-arg={lib}"]
    else:
        names = [f"mix_{i:03d}" for i in range(1, count + 1)]
        code = ('extern "Rust"{' + ''.join(f'fn {x}(a:u64,b:u64)->u64;' for x in names)
                + '}fn main(){let fns:[unsafe extern "Rust" fn(u64,u64)->u64;'
                + str(count) + ']=[' + ','.join(names)
                + '];for f in fns {for (a,b) in [(0,1),(42,42),(u64::MAX,0),(0,u64::MAX),'
                  '(u64::MAX,u64::MAX),(7654321,1234567)]{println!("{}",unsafe{f(a,b)});}}}')
        extra = []
    for name in names:
        symbol, = [s for s in defs if s.endswith(name)]
        require(tag == "stock" or symbol == name, symbol)
        code = code.replace(f"fn {name}(", f'#[link_name="{symbol}"] fn {name}(')
    caller = folder / f"{tag}.rs"
    caller.write_text(code)
    exe = folder / f"call-{tag}"
    invoke(folder, tag + "-link", [control.RUSTC, caller, "--edition=2021", "-O", "-Cpanic=abort",
                                    f"-Clink-arg={obj}", *extra, "-o", exe])
    invoke(folder, tag + "-run", [exe])
    output = (folder / f"{tag}-run.out").read_bytes()
    require(output == (folder / "stock-run.out").read_bytes(), f"execution differs for {folder}/{tag}")
    require(len(output) == 1_112_064 if extra else len(output.splitlines()) == count * 6, (tag, len(output)))
    return sha(output)


def diagnostics(folder, tag, count, mode, schedule):
    lines = (folder / f"{tag}.out").read_text().splitlines()
    bodies = [s for s in lines if s.startswith("body ")]
    roots = [s for s in bodies if s.split()[1] == s.split()[2]]
    failed = [s for s in roots if " error=0 " not in s]
    require(len(bodies) == count and len(roots) == (67 if count == 74 else count), (tag, len(bodies)))
    if schedule != "cpu":
        times = [s.split() for s in lines if s.startswith("root_ns ")]
        require(len(times) == len(roots) and all(0 < int(a) < int(b) for _, _, a, b in times), tag)
    if folder.name == "duplicate":
        second = (folder / "lib.rs").read_text().rindex("pub fn same")
        require(failed == [bodies[1]] and all(" Fn 'same'" in s for s in bodies)
                and " error=16 " in failed[0] and f" Item/ lo={second} " in failed[0], bodies)
    elif folder.name == "rustc_lexer":
        first, expected = ("new", 59) if mode == "resolved" else ("nth_char", 54)
        require(len(failed) == expected and f" '{first}' " in failed[0], (tag, failed[:1]))
    else:
        require(not failed, failed[:1])
    files = [".facts"] + ([".facts.cfg"] if mode == "typed" else [])
    checks = {ext: sha((folder / f"{tag}{ext}").read_bytes()) for ext in files}
    facts = [s for s in lines if s.startswith(("body ", "control ", "type ", "flow ", "substitution ", "external "))]
    return dict(binary=checks, diagnostics=sha("\n".join(facts).encode()), roots=len(roots),
                failed=len(failed), first=failed[:1])


def benchmark(folder, mode, schedule, block, count):
    tag = f"{mode}-{schedule}" + (f"-{block}" if block else "")
    cmd = [folder.parent / mode, schedule, folder / f"{mode}.qin"]
    rejection = folder.name in REFUSALS
    obj, cold = folder / f"{tag}.o", folder / f"{tag}-cold.o"
    exit_code = 3 if rejection else 0
    cold_us = invoke(folder, tag + "-cold", [*cmd, cold], expected=exit_code)
    wall = invoke(folder, tag, [*cmd, folder / f"{tag}.facts", obj], expected=exit_code)
    proof = diagnostics(folder, tag, count, mode, schedule)
    if rejection:
        reason = (folder / f"{tag}.err").read_text()
        require(re.fullmatch(r"reject [1-9]\d* bodies, no object\n", reason)
                and reason == (folder / f"{tag}-cold.err").read_text()
                and not obj.exists() and not cold.exists(), (tag, reason))
        proof["rejection"] = reason.strip()
    else:
        require(obj.read_bytes() == cold.read_bytes(), f"cold object mismatch {tag}")
        proof.update(elf=sha(obj.read_bytes()), elf_bytes=obj.stat().st_size)
    cold_log = (folder / f"{tag}-cold.out").read_text()
    log = (folder / f"{tag}.out").read_text()
    setup, = re.findall(r"setup_us ([.0-9]+)", cold_log)
    first, = re.findall(r"region_us ([.0-9]+)", cold_log)
    warmup, *samples = map(float, re.findall(r"region_us ([.0-9]+)", log))
    require(len(samples) == 5 and min(samples) > 0, tag)
    timings = dict(cold_us=cold_us, setup_us=float(setup), first_us=float(first), diagnostic_us=wall,
                   warmup_us=warmup, samples_us=samples, warm_us=median(samples))
    return proof, timings


def relocations(folder, mode, obj):
    invoke(folder, mode + "-relocs", ["readelf", "-rW", obj])
    log = (folder / f"{mode}-parallel.out").read_text()
    imports = [s.split()[-1] for s in log.splitlines() if s.startswith("external ")]
    relocs = (folder / f"{mode}-relocs.out").read_text()
    linked = re.findall(r"R_AARCH64_CALL26\s+\w+\s+(\S+)", relocs)
    require(len(imports) == 2 and linked == (imports[::-1] if folder.name == "reverse" else imports),
            (folder.name, mode, imports, linked))
    return linked


def screen(folder, result, mode, deps, rng):
    count = result["bodies"]
    data = result[mode]
    blocks = data["blocks"] = []
    for block in range(3 if count == 192 else 1):
        order = SCHEDULES.copy()
        rng.shuffle(order)
        timings = {}
        for schedule in order:
            proof, timings[schedule] = benchmark(folder, mode, schedule, block, count)
            require(data.setdefault("proof", proof) == proof, (folder, mode, schedule, proof))
        blocks.append(dict(order=order, timings=timings))
    for schedule in SCHEDULES:
        data[schedule] = {key: median(b["timings"][schedule][key] for b in blocks)
                          for key in ("cold_us", "first_us", "setup_us", "warm_us")}
        if schedule != "parallel":
            ratios = [b["timings"][schedule]["warm_us"] / b["timings"]["parallel"]["warm_us"] for b in blocks]
            data[schedule].update(ratios=ratios, median_ratio=median(ratios))
    if folder.name not in REFUSALS:
        obj = folder / f"{mode}-parallel.o"
        if folder.name in IMPORTS:
            data["linked"] = relocations(folder, mode, obj)
        data["execution"] = execute(folder, mode, obj, count, deps)
    print(folder.name, mode, {s: data[s]["warm_us"] for s in SCHEDULES}, flush=True)


def main():
    root = setup()
    deps = dependencies(root)
    lexer = unicode_source("rustc_lexer", "0.1.0")
    rng = random.Random(80)
    results = dict(dependencies=deps)
    for name in ["duplicate", "rustc_lexer", "identifier", "reverse", "8", "64", "192"]:
        folder = root / name
        source, count = fixture(folder, lexer)
        row = results[name] = compile_inputs(folder, source, count, deps, imports=name in IMPORTS)
        if name not in REFUSALS:
            row["execution"] = execute(folder, "stock", folder / "stock.o", count, deps)
        for mode in POLICIES:
            screen(folder, row, mode, deps, rng)
            write(root / "results.json", results)


if __name__ == "__main__":
    main()
