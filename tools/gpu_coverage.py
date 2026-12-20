"""Functional coverage on GX10. The frozen CPU build, GPU probe and hybrid CLI are distinct."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import control
import corpus
import oracle

WORKER = control.ROOT / "runs/worker"
FIXTURES = control.ROOT / "tools/oracle"


def frozen():
    coverage = {}
    for name, (args, expected) in corpus.cases().items():
        records = Path.cwd() / "frozen" / name
        records.mkdir(parents=True)
        with tempfile.TemporaryDirectory() as target:
            env = dict(corpus.build_env(target), RUSTC=str(oracle.FORK),
                       RUSTC_WRAPPER=str(control.ROOT / "tools/probe_crate.py"),
                       COVERAGE_RECORDS=str(records), COVERAGE_WORKER=str(WORKER))
            command = corpus.build_command(name, "release")
            run = subprocess.run(command, cwd=corpus.SUITE, env=env, stdout=subprocess.PIPE, check=True)
            artifacts = [m for m in map(json.loads, run.stdout.splitlines())
                         if m["reason"] == "compiler-artifact" and not m["fresh"]]
            corpus.check_output(Path(target) / "release" / name, args, expected)
        units = [json.loads(p.read_text()) for p in records.glob("*/unit.json")]
        if not units or len(artifacts) != len(units):
            raise SystemExit(f"{name}: {len(artifacts)} Cargo artifacts but {len(units)} probes")
        coverage[name] = sorted(units, key=lambda u: (u["package"], u["crate"]))
        print(f"{name}: CPU output {expected}, {len(units)} GPU rejections", flush=True)
    return coverage


def upstream():
    tests = control.FORK / "tests"
    run = tests / "ui/generics/generic-fn-infer.rs"
    codegen = tests / "codegen-llvm/function-arguments-noopt.rs"
    ui = tests / "ui/parser/ternary_operator.rs"
    for compiler in (control.RUSTC, oracle.FORK):
        oracle.invoke(compiler, run, "-o", "generic")
        oracle.invoke("./generic")
        oracle.invoke(compiler, codegen, "--emit=llvm-ir", "-Copt-level=0",
                      "-Cno-prepopulate-passes", "-o", "arguments.ll")
        if "zeroext i1 @boolean(i1 zeroext %x)" not in Path("arguments.ll").read_text():
            raise SystemExit("Incorrect boolean ABI in CPU LLVM IR")
    expected = oracle.invoke(control.RUSTC, ui, allow_failure=True)
    failed = oracle.invoke(oracle.FORK, ui, backend=WORKER, allow_failure=True)
    if (failed.returncode != 1 or failed.stderr != expected.stderr
            or b"Rust has no ternary operator" not in failed.stderr):
        raise SystemExit("GPU opt-in changed parser diagnostics")

    # Reuse the exact upstream Rust bodies without their main or no_mangle export.
    identity = re.search(r"fn id<T>.*", run.read_text())[0]
    boolean = re.search(r"fn boolean\(.*?\n}", codegen.read_text(), re.S)[0]
    Path("generic.rs").write_text(f"""#![no_std]
{identity}
{boolean}
#[no_mangle]
pub extern "C" fn gpu_entry(x: u64, n: u64) -> u64 {{
    if boolean(id(x < n)) {{ id(x) }} else {{ id(n) }}
}}
""")


def exports():
    """Call the stock Rust symbol directly, including when gpu_entry never uses it."""
    header = '#![no_std]\n#[no_mangle] pub extern "C" fn gpu_entry(x:u64,n:u64)->u64'
    flags = [*oracle.FLAGS, "-Cpanic=abort"]
    for case, expr in (("unused", "x+n"), ("called", "api(x)+n")):
        source = case + ".rs"
        Path(source).write_text(header + " { " + expr + " }\n"
                                "#[inline(never)] pub fn api(x:u64)->u64 { x+1 }\n")
        for opt in (0, 3):
            names = {}
            # StableCrateId hashes the compiler version. Check the stock ABI
            # separately and require exact name parity with same-fork LLVM.
            for mode, compiler, worker in (("stock", control.RUSTC, None),
                                           ("cpu", oracle.FORK, None),
                                           ("gpu", oracle.FORK, WORKER)):
                stem = f"{case}{opt}-{mode}"
                obj = stem + ".o"
                run = oracle.invoke(compiler, *flags, f"-Copt-level={opt}", source,
                                    "-o", obj, backend=worker, allow_failure=True)
                Path(obj + ".stderr").write_bytes(run.stderr)
                if run.returncode or (worker and b"GPU upload=" not in run.stderr):
                    raise SystemExit(f"Export compile failed: {obj}.stderr")
                symbols = oracle.invoke("readelf", "-Ws", obj)
                Path(obj + ".symbols").write_text(symbols)
                names[mode] = sorted(re.findall(r"FUNC\s+GLOBAL\s+DEFAULT\s+\d+\s+(\S+)", symbols))
                if not worker:
                    api, = [name for name in names[mode] if "api" in name]
                    if sorted(["gpu_entry", api]) != names[mode] or not api.endswith("3api"):
                        raise SystemExit(f"{stem}: unexpected public symbols {names[mode]}")
                    Path("caller.rs").write_text(f"""
extern "Rust" {{ #[link_name="{api}"] fn api(x:u64)->u64; }}
extern "C" {{ fn gpu_entry(x:u64,n:u64)->u64; }}
fn main() {{
    for x in [0u64, 1, 1<<63, u64::MAX] {{
        assert_eq!(unsafe {{api(x)}}, x.wrapping_add(1));
        assert_eq!(unsafe {{gpu_entry(x, 7)}}, x.wrapping_add({7 + (case == 'called')}));
    }}
}}
""")
                elif names["cpu"] != names["gpu"]:
                    raise SystemExit(f"{stem}: export mismatch {names}")
                elif case == "called":
                    relocs = oracle.invoke("readelf", "-Wr", obj)
                    if not re.search(r"R_AARCH64_CALL26.*\b" + re.escape(api) + r"\b", relocs):
                        raise SystemExit(f"{stem}: missing call to {api}")
                oracle.invoke(control.RUSTC, "--edition=2021", "caller.rs", "-Clink-arg=" + obj, "-o", stem)
                oracle.invoke("./" + stem)

    basic = header + " { x+n }\n"
    Path("bti.rs").write_text(basic)
    # Inspect unlinked objects only. The stock sysroot does not have BTI enabled.
    bti = ["-Zbranch-protection=bti", "-Cunsafe-allow-abi-mismatch=branch-protection"]
    oracle.invoke(control.RUSTC, *flags, *bti, "bti.rs", "-o", "bti-stock.o")
    asm = oracle.invoke("objdump", "-dr", "bti-stock.o")
    Path("bti-stock.asm").write_text(asm)
    if not re.search(r"<gpu_entry>:\s+0:\s+d503245f\s+bti\s+c\b", asm):
        raise SystemExit("Missing BTI c on the stock function entry")
    for case, extra, body, reason in (
        ("bti", bti, "", b"branch protection"),
        ("public_generic", [], "#[inline(never)] pub fn api<T>(x:T)->T { x }", b"non-generic"),
        ("public_inline", [], "#[inline] pub fn api(x:u64)->u64 { x }", b"inline(never)"),
        ("public_bool", [], "#[inline(never)] pub fn api(x:bool)->bool { x }", b"signature"),
    ):
        Path(case + ".rs").write_text(basic + body)
        obj = case + "-gpu.o"
        result = oracle.invoke(oracle.FORK, *flags, *extra, case + ".rs", "-o", obj,
                               backend=WORKER, allow_failure=True)
        Path(obj + ".stderr").write_bytes(result.stderr)
        if (result.returncode != 1 or Path(obj).exists() or b"GPU definitions=" in result.stderr
                or b"GPU unsupported" not in result.stderr or reason not in result.stderr):
            raise SystemExit(f"Expected pre-dispatch rejection: {obj}.stderr")
    print("O0/O3 Rust export ABI, BTI and unsupported public roots passed", flush=True)


def stress():
    tests = {
        "spill": (lambda x, n: (x + n + 79) & oracle.MAX, ("spills",)),
        "fold": (lambda x, n: (x + 0x123456789abcdef9 if x < n else n - 0x123456789abcdef9)
                 & oracle.MAX, ("folds", "dead")),
        "generic": (min, ()),
    }
    counters = {}
    for name, (evaluate, required) in tests.items():
        source = name + ".rs"
        if name != "generic":
            shutil.copy(FIXTURES / source, source)
        for suffix, compiler, worker in [("cpu", control.RUSTC, None), ("gpu", oracle.FORK, WORKER)]:
            stem = name + "-" + suffix
            oracle.compile_object(compiler, source, stem + ".o", worker)
            oracle.compare(stem, ((x, n, evaluate(x, n)) for x, n in oracle.cases()))
        log = Path(stem + ".o.stderr").read_text()
        counts = dict(re.findall(r"(instances|spills|folds|dead)=(\d+)", log))
        if "GPU upload=" not in log or any(int(counts[key]) < 1 for key in required):
            raise SystemExit(f"Missing GPU work for {name}: {log}")
        if name == "generic":
            symbols = oracle.invoke("readelf", "-Ws", stem + ".o")
            if not all(key in symbols for key in ("id.u64", "id.bool")):
                raise SystemExit(f"Missing specialization: {symbols}")
        counters[name] = counts
    print("Device counters", counters, flush=True)
    return counters


def optimized():
    """Test O3 leaf selection, counted loops, exhaustion, and spill fallback."""
    header = '#![no_std]\n#[no_mangle] pub extern "C" fn gpu_entry(x:u64,n:u64)->u64'
    nested = "\n".join(f"fn f{i}(x:u64)->u64 {{ f{i+1}(x)+1 }}" for i in range(18))
    tests = {
        "wide": (FIXTURES / "fold.rs").read_text(),
        "spilled": (FIXTURES / "spill.rs").read_text(),
        "arm": (FIXTURES / "kernel.rs").read_text().replace(
            "x < 10, x + 3, x - 2", "x > 12, x - 0x1234_5678_9abc_def0, x + 9"),
        "shift": header + " { let a = x+x; let b = a+a; b+b+n }",
        "branch": header + " { if x > n { if n > 1 { x-n } else { n } } else { x } }",
        "deep": header + " { f0(x)+n }\n" + nested + "\nfn f18(x:u64)->u64 { x }",
        "carry": header + " { let mut i=n; let mut y=x; let mut z=n; "
                 "while i>0 { z+=y; y+=z; i-=1; } y }",
    }
    results = {}
    for name, source in tests.items():
        Path(name + ".rs").write_text(source)
        expected = []
        for suffix, compiler, worker in [("cpu", control.RUSTC, None), ("gpu", oracle.FORK, WORKER)]:
            stem = name + "-" + suffix
            obj = stem + ".o"
            run = oracle.invoke(compiler, *oracle.FLAGS, "-Cpanic=abort", "-Copt-level=3",
                                name + ".rs", "-o", obj, backend=worker, allow_failure=True)
            Path(obj + ".stderr").write_bytes(run.stderr)
            if run.returncode or (worker and b"GPU upload=" not in run.stderr):
                raise SystemExit(f"optimized compile failed: {obj}.stderr")
            assembly = oracle.invoke("objdump", "-dr", obj)
            Path(obj + ".asm").write_text(assembly)
            if not worker:
                oracle.invoke(control.RUSTC, "--edition=2021", "driver.rs", "-Clink-arg=" + obj, "-o", stem)
                for x, n in oracle.cases():
                    expected.append((x, n, int(oracle.invoke("./" + stem, str(x), str(n)))))
            else:
                oracle.compare(stem, expected)
        required = dict(wide="csel", arm="csel", shift="lsl", branch="csel",
                        deep="CALL26", spilled="CALL26", carry="sp")
        if required[name] not in assembly or (name == "spilled" and not re.search(rb"spills=[1-9]", run.stderr)):
            raise SystemExit(f"Missing optimized selection or fallback in {obj}.asm")
        results[name] = len(expected)
    for name in ("memory", "aggregate", "drop"):
        obj = name + "-o3.o"
        result = oracle.invoke(oracle.FORK, *oracle.FLAGS, "-Cpanic=abort", "-Copt-level=3",
                               FIXTURES / (name + ".rs"), "-o", obj, backend=WORKER, allow_failure=True)
        Path(obj + ".stderr").write_bytes(result.stderr)
        if result.returncode != 1 or Path(obj).exists() or b"unsupported" not in result.stderr.lower():
            raise SystemExit(f"Missing rejection in {obj}.stderr")
    print("O3 native comparisons", results, flush=True)
    return results


def mixed():
    work = shutil.copytree(corpus.SUITE, Path("workspace"))
    cli = work / "args-cli"
    shutil.copy(FIXTURES / "mixed-main.rs", cli / "src/main.rs")
    shutil.copy(FIXTURES / "mixed-build.rs", cli / "build.rs")
    shutil.copy(FIXTURES / "kernel.rs", cli / "kernel.rs")
    command = corpus.build_command("args-cli", "dev")
    os.environ.update(KERNEL_WORKER=str(WORKER), KERNEL_RUSTC=str(oracle.FORK))

    def build(target, value):
        env = dict(corpus.build_env(target), RUSTC=str(control.RUSTC))
        subprocess.run(command, cwd=work, env=env, stdout=subprocess.DEVNULL, check=True)
        corpus.check_output(target / "debug/args-cli", ["0", "1"], value)
        (obj,) = target.glob("debug/build/args-cli-*/out/kernel.o")
        return obj.read_bytes()

    with tempfile.TemporaryDirectory() as temp:
        target = Path(temp) / "incremental"
        first = build(target, 4)
        kernel = cli / "kernel.rs"
        kernel.write_text(kernel.read_text().replace("x + 3", "x + 7"))
        changed = build(target, 8)
        if first == changed or changed != build(Path(temp) / "clean", 8):
            raise SystemExit("Edited kernel object unchanged or different from clean build")
        corpus.edit(work, "args-cli", "public")
        if build(target, 17) != changed or build(Path(temp) / "public", 17) != changed:
            raise SystemExit("Unrelated host dependency edit changed GPU object")
    print("Hybrid Cargo CLI passed edited and clean builds", flush=True)


def main():
    os.environ.pop("RUSTC_GPU_BACKEND", None)
    directory = Path(tempfile.mkdtemp(prefix="coverage-", dir=control.ROOT / "runs"))
    os.chdir(directory)
    print(directory, flush=True)
    metadata = dict(control.preflight(), worker=control.verified_worker(),
                    candidate=oracle.compiler_identity(oracle.FORK))
    Path("identity.json").write_text(json.dumps(metadata, indent=2))
    shutil.copy(FIXTURES / "driver.rs", ".")
    exports()
    upstream()
    counters = stress()
    o3 = optimized()
    mixed()
    units = frozen()
    Path("results.json").write_text(json.dumps(dict(device=counters, optimized=o3, frozen=units), indent=2))


if __name__ == "__main__":
    main()
