"""Fresh release graphs outside the frozen suite, plus its unchanged compiler graph."""
from contextlib import nullcontext
import json
from pathlib import Path
import random
import subprocess
import sys
import sampling

from resident import CLIENT, HERE, Service, graph, check, require, sha, verify
from graph import baseline, corpus, member
import tracing

sys.path.insert(0, str(HERE.parent/"whole-memory"))
import check_memory

CRATES = [f"model{i:02}" for i in range(16)]
PAIR = ["unicode_ident", "adler2"]
MODELS = 512
SEED = 520023


def models(folder, index):
    rng = random.Random(SEED+index)
    code, values = [], []
    for i in range(MODELS):
        k, x, trips = rng.getrandbits(64), i+index, 1+(i % 64)
        code.append(f"""pub fn model_{i}(mut x:u64, mut n:usize)->u64 {{
    while n > 0 {{
        if (x & 1) == 1 {{ x ^= {k}; }} else {{ x += {k}; }}
        x *= 3;
        n -= 1;
    }}
    x
}}
""")
        for _ in range(trips):
            x = ((x ^ k if x % 2 else x + k)*3) & ((1<<64)-1)
        values.append(x)
    folder.mkdir()
    (folder/"lib.rs").write_text("".join(code))
    return values


def manifest(name):
    return f'[package]\nname="{name}"\nversion="0.1.0"\nedition="2021"\n'


def extra(work, kind):
    work.mkdir()
    config = manifest("driver") + """
[workspace]
[profile.release]
codegen-units=1
lto=false
[[bin]]
name="driver"
path="main.rs"
[dependencies]
"""
    if kind == "pair":
        check.unicode_source()
        check_memory.adler_source()
        config += 'unicode-ident="=1.0.27"\nadler2={version="=2.0.1", default-features=false}\n'
        src = (HERE.parent/"whole-memory/adler_client.rs").read_text().replace("subject::","adler2::")
        src = src.replace("fn main() {", """fn main() {
            let mut out=Vec::new();
            for c in (0..=0x10ffff).filter_map(char::from_u32) {
                let b = unicode_ident::is_xid_start(c) as u8 | ((unicode_ident::is_xid_continue(c) as u8)<<1);
                out.push(b);
            }
            std::io::Write::write_all(&mut std::io::stdout(), &out).unwrap();
        """)
        expected = None
    else:
        expected = bytearray()
        src = "fn main(){ use std::io::Write; let mut out=Vec::new();\n"
        for index, name in enumerate(CRATES):
            config += f'{name}={{path="{name}"}}\n'
            vals = models(work/name, index)
            (work/name/"Cargo.toml").write_text(manifest(name) + '[lib]\npath="lib.rs"\n')
            funcs = ",".join(f"{name}::model_{i}" for i in range(MODELS))
            src += f"""for (i,f) in [{funcs}].into_iter().enumerate(){{
                out.extend_from_slice(&f((i+{index}) as u64,1+i%64).to_le_bytes());
            }}
"""
            for val in vals:
                expected.extend(val.to_bytes(8, "little"))
        src += "std::io::stdout().write_all(&out).unwrap();}\n"
    (work/"Cargo.toml").write_text(config)
    (work/"main.rs").write_text(src)
    subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=work, check=True,
                   env=check.env_for(work), timeout=30)
    return expected


def outputs(root, target, gpu, names, expected):
    binary = target/"release/driver"
    values = subprocess.check_output([binary], timeout=30)
    (root/"values").write_bytes(values)
    require(expected is None or values == expected, "native client mismatch")
    units = [m for m in map(json.loads,(root/"cargo.jsonl").read_text().splitlines())
             if m["reason"] == "compiler-artifact"]
    require(len(units)==len(names)+1 and not any(u["fresh"] for u in units), "wrong fresh units")
    if not gpu:
        return {}, []
    lines = (root/"cargo.stderr").read_text().splitlines()
    rows = [dict(x.split("=", 1) for x in line.split()[2:]) for line in lines
            if line.startswith("GPU receipt ")]
    require(sorted(r["crate"] for r in rows) == sorted(names), rows)
    linked = graph.text_symbols(binary)
    objects = {}
    for r in rows:
        name = r["crate"]
        unit, = [u for u in units if u["target"]["name"] == name]
        archive, = [Path(p) for p in unit["filenames"] if p.endswith(".rlib")]
        obj = member(archive)
        require(r["object"] == graph.fingerprint(obj), "archive receipt mismatch")
        objects[name] = sha(obj)
        if name in PAIR:
            fn = "is_xid_start" if name == "unicode_ident" else "adler32_slice"
            symbol = graph.unique_root(graph.text_symbols(archive), linked, name, fn)
            graph.require_trap(binary, root/f"trap-{name}", symbol)
        else:
            require(sum(name in s and "model_" in s for s in linked) == MODELS, name)
    return objects, rows


def cargo(root, kind, work, mode, expected, *, trace=False, warm=False):
    root.mkdir()
    target = root/"target"
    stock = mode == "stock"
    batch = mode in ("serial","live")
    gpu = not stock and mode != "llvm"
    backend = CLIENT if batch else "llvm" if mode == "llvm" else check.WORKER
    if kind == "frozen":
        env = graph.env(target,"gpu",backend)
        cmd = corpus.build_command(graph.PACKAGE,"release")
    else:
        names = PAIR if kind == "pair" else CRATES
        env = graph.env(target,"stock" if stock else "disabled")
        if not stock:
            env.update(RUSTC_GPU_WHOLE=",".join(names), RUSTC_GPU_BACKEND=str(backend))
            if kind == "pair":
                env.update(RUSTC_GPU_TYPED="1",RUSTC_GPU_OPTIMIZE="1")
            else:
                env.update(RUSTC_GPU_HIR="1")
        if kind == "pair":
            env["RUSTFLAGS"] = "-Zinline-mir=yes -Zinline-mir-hint-threshold=1000 -Zinline-mir-threshold=120"
        cmd = corpus.build_command("driver","release")
    server = Service(root/"service", slots=4 if kind=="hir" else 2, mode=mode, warm=warm,
                     trace=trace, large=kind=="hir") if batch else nullcontext()
    with server as service:
        if service:
            env.update(service.env)
        trial = baseline.invoke(cmd, work, env, root/"cargo")
    stderr = (root/"cargo.stderr").read_text()
    if kind == "frozen":
        libs = graph.inspect(root/"cargo",target,"gpu",probes=root)["libraries"]
        objects = {k:v["object"] for k,v in libs.items()}
        receipts = [v["receipt"] for v in libs.values()]
    else:
        objects, receipts = outputs(root,target,gpu,names,expected)
    result = dict(trial,objects=objects)
    if not gpu:
        require("GPU receipt " not in stderr,"unwanted GPU")
        if kind=="hir" and mode=="llvm":
            linked = graph.text_symbols(target/"release/driver")
            for name in names:
                require(sum(name in s and "model_" in s for s in linked) == MODELS, name)
    if service:
        rows = service.rows()
        verify(rows,stderr,receipts)
        result.update(stats=service.stats, rows=rows)
        if trace:
            result["trace"] = tracing.inspect(service, trial["wall_ns"])
            print(kind, mode, "overlap us", result["trace"]["overlap_us"],flush=True)
    (root/"result.json").write_text(json.dumps(result, indent=2))
    print(kind,mode, "warm" if warm else "cold", trial["wall_ns"]/1e6,flush=True)
    return result


def compare(root, kind):
    root.mkdir()
    if kind == "frozen":
        work, _ = graph.workspace(root/"fixture")
        expected = None
    else:
        work = root/"work"
        expected = extra(work,kind)
        cargo(root/"stock",kind,work,"stock",expected)
        expected = (root/"stock/values").read_bytes()
    result = {}
    for label, mode in [("direct","direct"),("cold","live"),("warm","live"),
                        ("serial","serial"),("trace-serial","serial"),("trace-live","live")]:
        result[label] = cargo(root/label,kind,work,mode,expected,trace=label.startswith("trace-"),
                              warm=label=="warm" or label.startswith("trace-"))
        require(result[label]["objects"] == result["direct"]["objects"],"nondeterministic output")
    if kind == "hir":
        result["confirmation"] = balanced(root,work,expected,result["direct"]["objects"])
    return result


def balanced(root, work, expected, reference):
    # Alternate which side of the GPU build the two controls occupy.
    # All three see fresh targets and the same verified source files.
    orders = [("stock","llvm","live"),("live","llvm","stock")]*5
    random.Random(SEED).shuffle(orders)
    rounds = []
    for i, order in enumerate([("stock","llvm","live")] + orders):
        block = {}
        for mode in order:
            folder = root/f"{i}-{mode}"
            row = cargo(folder,"hir",work,mode,expected)
            if mode == "live":
                require(row["objects"] == reference,"wrong 16-crate archive")
                duration = row["stats"]["elapsed_ns"]
            else:
                duration = row["wall_ns"]
            binary = folder/"target/release/driver"
            block[mode] = dict(wall_ns=duration,quality=sampling.runtime(binary,expected))
        if i:
            rounds.append(block)
    result = dict(rounds=rounds)
    for control in ("stock","llvm"):
        result[control] = dict(
            speed=sampling.summary([r[control]["wall_ns"]/r["live"]["wall_ns"] for r in rounds]),
            runtime=sampling.summary([r["live"]["quality"]["median_ns"]/
                                      r[control]["quality"]["median_ns"] for r in rounds]))
    return result
