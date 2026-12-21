"""Checked native loops, independent of the frozen process-latency gate."""

from contextlib import contextmanager, nullcontext
import json
import os
from pathlib import Path
import random
import re
import statistics
import struct
import subprocess
import time
import zlib

from profiles import HERE, CLIENT, SELECTED, Service, baseline, confirm, control, corpus, graph, require, save
import graphs

SEED = confirm.SEED
MODES = ["stock", "disabled", "llvm", "gpu"]
CHECKS = {
    "adler2": (32, """
    let data: Vec<u8> = (0..100_001u64).map(|i| (i*37+seed) as u8).collect();
    let mut values = vec![0u64; 2];
    let start = now_ns();
    for _ in 0..repeat {
        let d = black_box(&data[1..]);
        let mut s = adler2::Adler32::new();
        s.write_slice(&d[..22208]);
        s.write_slice(&d[22208..]);
        values[0] += s.checksum() as u64;
        values[1] += adler2::adler32_slice(d) as u64;
    }"""),
    "unicode_xid": (100_000, """
    use unicode_xid::UnicodeXID;
    let mut input = ['α', '中', '9', '_', '!', '́'];
    input.rotate_left(seed as usize % 6);
    let mut values = vec![0u64; input.len()];
    let start = now_ns();
    for _ in 0..repeat {
        for (i,c) in black_box(input).into_iter().enumerate() {
            values[i] += c.is_xid_start() as u64 + 2*c.is_xid_continue() as u64;
        }
    }"""),
    "rustc_lexer": (50_000, """
    let mut input = ["αβ ", "á ", "xyz_9 ", "中 ", "123 ", "//comment"];
    input.rotate_left(seed as usize % 6);
    let mut values = vec![0u64; input.len()];
    let start = now_ns();
    for _ in 0..repeat {
        for (i,word) in black_box(input).into_iter().enumerate() {
            values[i] += rustc_lexer::first_token(word).len as u64;
        }
    }"""),
}
MASK = (1 << 64)-1


@contextmanager
def pinned(cpus):
    previous = os.sched_getaffinity(0)
    try:
        os.sched_setaffinity(0, cpus)
        require(os.sched_getaffinity(0) == cpus, f"CPU pin failed {cpus}")
        yield
    finally:
        os.sched_setaffinity(0, previous)


def stimulus(name, model_bytes):
    if name == "models":
        count = graphs.MODELS * len(graphs.CRATES)
        require(len(model_bytes) == 8*count, "wrong independent model vector")
        values = struct.unpack(f"<{count}Q", model_bytes)
        functions = ",".join(f"{crate}::model_{i}" for crate in graphs.CRATES
                             for i in range(graphs.MODELS))
        repeat = 16
        code = f"""
    let table: [fn(u64,usize)->u64; {count}] = black_box([{functions}]);
    let mut values = vec![0u64; table.len()];
    let start = now_ns();
    for _ in 0..repeat {{
        for j in 0..table.len() {{
            let pos = (j+seed as usize) % table.len();
            let i = pos % {graphs.MODELS};
            let x = i + pos/{graphs.MODELS};
            let value = table[pos](black_box(x as u64), 1+i%64);
            values[pos] = values[pos].wrapping_add(value);
        }}
    }}"""
    else:
        repeat, code = CHECKS[name]
        if name == "adler2":
            values = [zlib.adler32(bytes((i*37+SEED)%256 for i in range(1,100_001)))] * 2
        else:
            values = [3,3,2,2,0,2] if name == "unicode_xid" else [4,3,5,3,3,9]
            cut = SEED % len(values)
            values = values[cut:]+values[:cut]
    source = (HERE/"timer.rs").read_text() + """
fn workload(repeat: usize, seed: u64) -> (u64, u64, Vec<u64>) {
""" + code + """
    black_box(&values);
    (start, now_ns(), values)
}
"""
    expected = b"".join(((v*repeat)&MASK).to_bytes(8, "little") for v in values)
    return source, [str(repeat), str(SEED)], expected


def build(root, work, names, mode):
    """Use whole-batch's release profiles. Each mode gets a clean Cargo target."""
    root.mkdir()
    target = root/"target"
    frozen = names == SELECTED
    models = names == graphs.CRATES
    env = graph.env(target, mode if frozen else ("stock" if mode == "stock" else "disabled"), CLIENT)
    if not frozen and mode in ("gpu", "llvm"):
        env.update(RUSTC_GPU_WHOLE=",".join(names),
                   RUSTC_GPU_BACKEND=str(CLIENT) if mode == "gpu" else "llvm")
        if models:
            env.update(RUSTC_GPU_HIR="1")
        else:
            env.update(RUSTC_GPU_TYPED="1", RUSTC_GPU_OPTIMIZE="1")
    if not frozen and not models:
        env["RUSTFLAGS"] = "-Zinline-mir=yes -Zinline-mir-hint-threshold=1000 -Zinline-mir-threshold=120"
    with Service(root/"service", large=models, slots=4 if models else 2) if mode == "gpu" else nullcontext() as service:
        if service:
            env.update(service.env)
        command = corpus.build_command(graph.PACKAGE if frozen else "driver", "release")
        baseline.invoke(command, work, env, root/"cargo")
    stderr = (root/"cargo.stderr").read_text()
    if frozen:
        graph.inspect(root/"cargo",target,mode)
    units = [m for m in map(json.loads,(root/"cargo.jsonl").read_text().splitlines())
             if m["reason"] == "compiler-artifact"]
    require(units and not any(u["fresh"] for u in units), "unexpected Cargo reuse")
    libs = {}
    for name in names:
        unit, = [u for u in units if u["target"]["name"] == name]
        lib, = [Path(p) for p in unit["filenames"] if p.endswith(".rlib")]
        libs[name] = lib
    if service:
        receipts = [dict(x.split("=", 1) for x in line.split()[2:]) for line in stderr.splitlines()
                    if line.startswith("GPU receipt ")]
        confirm.resident.verify(service.rows(), stderr, receipts)
        require(sorted(r["crate"] for r in receipts) == sorted(names), "missing quality dispatch")
        for r in receipts:
            require(graph.fingerprint(graph.member(libs[r["crate"]])) == r["object"],
                    f"wrong archive for {r['crate']}")
    else:
        require("GPU receipt " not in stderr, "unwanted device activity")
    save(root/"policy.json", {k:v for k,v in env.items() if k.startswith(("RUSTC","RUSTFLAGS"))})
    return libs


def checksum(output):
    total = 0
    for (x,) in struct.iter_unpack("<Q",output):
        total = (((total << 7) | (total >> 57)) & MASK) ^ x
    return total


def execute(command, expected, digest):
    start = time.monotonic_ns()
    run = subprocess.run(command, capture_output=True, check=True, timeout=30)
    end = time.monotonic_ns()
    entered, before, after, writing, done, value = map(int, run.stderr.split())
    require(value == digest and run.stdout == expected, f"native checksum mismatch {command}")
    require(start <= entered <= before < after <= writing <= done <= end, "native clock order")
    return dict(launch=entered-start, setup=before-entered, loop=after-before, encode=writing-after,
                stdout=done-writing, shutdown=end-done, process=end-start, checksum=value)


def sample(root, commands, expected):
    digest = checksum(expected)
    rounds, rng = [], random.Random(SEED)
    with pinned({9}):
        with (root/"samples.jsonl").open("x",buffering=1) as log:
            for i, order in enumerate(confirm.confirmation.orders(rng,MODES)):
                trial = {}
                for mode in order:
                    row = trial[mode] = execute(commands[mode],expected,digest)
                    print(json.dumps(dict(iteration=i,mode=mode,ns=row)),file=log)
                rounds.append(trial)
        try:
            execute([*commands["gpu"], "mutate"],expected,digest)
        except RuntimeError as err:
            require("native checksum mismatch" in str(err), err)
            mutation = str(err)
        else:
            raise RuntimeError("checksum mutation escaped detection")
    rows = rounds[1:]
    ratios = {mode:confirm.stats.paired([r["gpu"]["loop"]/r[mode]["loop"] for r in rows],rng)
              for mode in MODES[:-1]}
    median_ns = {mode:{k:statistics.median(r[mode][k] for r in rows)
                       for k in rows[0][mode] if k != "checksum"} for mode in MODES}
    return dict(gpu_over=ratios, median_ns=median_ns, expected_sha256=graph.sha(expected),
                checksum=digest, mutation=mutation, passes=all(s["ci95"][1] <= 1.05 for s in ratios.values()))


def inspect(folder, command, names, mode):
    """Preserve native sizes, CFI, static instruction mix and exercised entry points."""
    binary = command[0]
    linked = graph.text_symbols(binary)
    if names == graphs.CRATES:
        probes = {name: ["model_0"] for name in names}
    else:
        probes = {name:graph.WITNESSES.get(name, ["adler32_slice"]) for name in names}
    symbols, hits = {}, {}
    for name in names:
        owned = [s for s in linked if name in s]
        if mode in ("gpu", "llvm") and names == graphs.CRATES:
            require(sum("model_" in s for s in owned) == graphs.MODELS, name)
        symbols[name] = len(owned)
        for fn in probes[name]:
            entries = [s for s in owned if fn in s]
            hit = hits[name+"-"+fn] = dict(symbols=entries)
            if mode in ("gpu","llvm"):
                require(len(entries)==1, f"missing or duplicate {name}::{fn}")
                clone = folder/f"trap-{name}-{fn}"
                hit.update(graph.require_trap(binary,clone,entries[0],command[1:]))
                clone.unlink()
    for filename, args in [("native.asm",["objdump","-d"]), ("frames",["readelf","-wf"]),
                           ("sizes",["nm","-S","--defined-only"])]:
        with (folder/filename).open("x") as stream:
            subprocess.run([*args,binary],check=True,stdout=stream)
    text, = [int(l.split()[1]) for l in control.output("size","-A",binary).splitlines()
             if l.startswith(".text ")]
    active = False
    instructions = loads = stores = 0
    with (folder/"native.asm").open() as stream:
        for line in stream:
            if line.endswith(">:\n"):
                active = any(name in line for name in names)
            elif active and re.match(r"^\s*[0-9a-f]+:\s+[0-9a-f]{8}",line):
                instructions += 1
                loads += bool(re.search(r"\bld\w+\s",line))
                stores += bool(re.search(r"\bst\w+\s",line))
    return dict(binary_sha256=graph.sha(binary.read_bytes()), bytes=binary.stat().st_size,
                text_bytes=text, symbols=symbols, probes=hits, instructions=instructions,
                static_loads=loads, static_stores=stores)


def measure(root):
    root.mkdir()
    results = {}
    for kind, names, cases in [("hir", graphs.CRATES, ["models"]),
                               ("pair", graphs.PAIR, ["adler2"]),
                               ("frozen", SELECTED, list(SELECTED))]:
        folder = root/kind
        folder.mkdir()
        if kind == "frozen":
            work, _ = graph.workspace(folder/"fixture")
            expected = None
        else:
            work = folder/"work"
            expected = graphs.extra(work,kind)
        libraries = {mode:build(folder/mode,work,names,mode) for mode in MODES}
        if kind == "hir":
            # The timed loop accumulates repeated values modulo 2^64. Check each
            # individual, unaccumulated model output in the original Cargo program.
            for mode in MODES:
                binary = folder/mode/"target/release/driver"
                require(subprocess.check_output([binary],timeout=30) == expected,
                        f"{mode}: model response mismatch")
        for name in cases:
            trial = root/name
            trial.mkdir()
            src, args, oracle = stimulus(name,expected)
            path = trial/"main.rs"
            path.write_text(src)
            records, commands = {}, {}
            selected = names if kind == "hir" else [name]
            for mode in MODES:
                out = trial/mode
                out.mkdir()
                binary = out/"client"
                rustc = control.RUSTC if mode == "stock" else control.CANDIDATE_RUSTC
                libs = libraries[mode]
                flags = [opt for n in selected for opt in ("--extern", f"{n}={libs[n]}")]
                deps = next(iter(libs.values())).parent
                confirm.check.run(out,[rustc,"--edition=2021","-O","-Ccodegen-units=1",
                                       "-L",f"dependency={deps}",*flags,path,"-o",binary],
                                  env=confirm.check.env_for(out))
                commands[mode] = [binary,*args]
                records[mode] = inspect(out,commands[mode],selected,mode)
            results[name] = dict(sample(trial,commands,oracle),native=records,args=args)
            save(root/"results.json",results)
            print(name,results[name]["gpu_over"]["stock"],flush=True)


def developer(root):
    """Recheck two CPU-only outliers with a common high-frequency CPU mask."""
    root.mkdir()
    rng = random.Random(SEED)
    summary = {}
    with pinned({5,6,7,8,9,15,16,17,18,19}), (root/"trials.jsonl").open("x",buffering=1) as log:
        for name, scenario in [("args-cli","dev"),("generic","public")]:
            groups = []
            for i, order in enumerate(confirm.confirmation.orders(rng,["stock","disabled"])):
                group = {}
                for mode in order:
                    path = root/f"{name}-{i}-{mode}"
                    path.mkdir()
                    role = "stock" if mode == "stock" else "fork"
                    row = confirm.confirmation.developer(path,name,*corpus.cases()[name],role,scenario,i)
                    log_path = path/f"{name}-{scenario}-{i}.stderr"
                    require("GPU receipt " not in log_path.read_text(), "GPU call in CPU-only graph")
                    group[mode] = row
                    print(json.dumps(dict(name=name,scenario=scenario,iteration=i,mode=mode,
                                          affinity=sorted(os.sched_getaffinity(0)),**row)),file=log)
                require(group["stock"]["rebuilt"] == group["disabled"]["rebuilt"], "wrong dirty units")
                groups.append(group)
            summary[name] = confirm.stats.fold(groups,"disabled",rng)
            summary[name]["disabled_over_stock"] = confirm.stats.paired(
                [r["disabled"]["wall_ns"]/r["stock"]["wall_ns"] for r in groups[1:]],rng)
            print(name,summary[name]["disabled_over_stock"],flush=True)
    save(root/"results.json",summary)
