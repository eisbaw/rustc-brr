"""GX10 differential tests. No source-specific answers inside the launchers."""

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "runs/resident-rustc"
CONTROL = ROOT / "runs/control/rust/build/host/stage1"
RUSTC = CONTROL / "bin/rustc"
LIB = Path("lib/rustlib/aarch64-unknown-linux-gnu/lib")
OUT = Path(tempfile.mkdtemp(prefix="trial-", dir=BASE))
GPU = BASE / "gpu"
CPU = BASE / "cpu"
RECORD = OUT / "commands.jsonl"
SYSTEM = {"PATH": "/usr/local/cuda/bin:/usr/bin:/bin"}
CRATES = "std panic_unwind object memchr addr2line gimli cfg_if rustc_demangle std_detect hashbrown rustc_std_workspace_alloc miniz_oxide adler2 unwind libc rustc_std_workspace_core alloc core compiler_builtins".split()
POISON = {
    "PATH": str(OUT / "empty"),
    "RUSTC": "/forbidden",
    "RUSTC_WRAPPER": "/forbidden",
    "CARGO": "/forbidden",
    "RUSTC_GPU_WORKER": "/forbidden",
}
print(OUT, flush=True)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(*argv, expected=0, env=None, cwd=OUT):
    args = list(map(str, argv))
    begin = time.monotonic_ns()
    result = subprocess.run(
        args, cwd=cwd, env={**os.environ, **(env or {})}, text=True, capture_output=True
    )
    elapsed = (time.monotonic_ns() - begin) / 1e6
    row = dict(
        argv=args,
        cwd=str(cwd),
        ms=elapsed,
        status=result.returncode,
        stdout=result.stdout,
        stderr=result.stderr,
    )
    with RECORD.open("a") as log:
        print(json.dumps(row), file=log)
    print(f"{Path(args[0]).name} exit={result.returncode} ms={elapsed:.2f}", flush=True)
    require(result.returncode == expected, repr(row))
    return result


def stage(name, sources):
    folder = OUT / name
    lib = folder / "sys" / LIB
    lib.mkdir(parents=True)
    for file in sorted((CONTROL / LIB).glob("*.rmeta")):
        shutil.copyfile(file, lib / file.name)
    for path, text in sources.items():
        (folder / path).write_text(text)
    return folder


def stats(result, n):
    print(result.stderr, flush=True)
    rows = [
        dict(re.findall(r"(\w+)=(\S+)", line))
        for line in result.stderr.splitlines()
        if line.startswith("guest=")
    ]
    require(len(rows) == n and all(int(row["steps"]) > 100000 for row in rows), rows)
    return rows


def compare_metadata():
    # Draw parameters only after the compiler and both launchers are sealed.
    random = 1 + secrets.randbelow(900000)
    names = ["generic", "edited", "type", "borrow"]
    roots = []
    for j, name in enumerate(names):
        sources = {
            "test.rs": """#![no_std]
mod choose;
macro_rules! from_module {
    ($value:expr) => { choose::maximum($value, 42) };
}
pub fn value() -> u32 { from_module!(SEED) }
pub use choose::maximum;
""".replace("SEED", str(random + j)),
            "choose.rs": """pub fn maximum<T: Ord>(x:T, y:T) -> T {
    if x > y { x } else { y }
}
""",
        }
        if j == 2:
            sources["test.rs"] = "#![no_std]\npub fn wrong() -> u32 { true }\n"
        if j == 3:
            sources["test.rs"] = (
                "#![no_std]\npub fn bad<'a>() -> &'a u32 { let n = 7; &n }\n"
            )
        roots.append(stage(name, sources))
    args = [
        str(path)
        for name, src in zip(names, roots)
        for path in (src, OUT / f"gpu-{name}")
    ]
    trace = OUT / "exec.trace"
    result = run(
        "/usr/bin/strace",
        "-f",
        "-e",
        "trace=execve,execveat",
        "-o",
        trace,
        GPU,
        "metadata",
        *args,
        expected=1,
        env=POISON,
    )
    calls = [x for x in trace.read_text().splitlines() if "execve" in x]
    require(len(calls) == 1 and str(GPU) in calls[0], calls)
    rows = stats(result, 4)
    require(
        max(int(r["begin_ns"]) for r in rows) < min(int(r["end_ns"]) for r in rows),
        "no device overlap",
    )
    # Each guest's diagnostic bytes precede its own counter line.
    logs = re.split(r"^guest=\d+ .*?$", result.stderr, flags=re.MULTILINE)
    for i, code in enumerate(["E0308", "E0515"], start=2):
        require([j for j, log in enumerate(logs) if code in log] == [i], logs)

    for j, (row, name) in enumerate(zip(rows, names)):
        ok = row["status"] == row["trap"] == "0"
        require(ok == (j < 2) and (OUT / f"gpu-{name}").exists() == ok, row)
        output = OUT / f"stock-{name}.rmeta"
        stock = run(
            RUSTC,
            "--edition=2021",
            "--crate-type=rlib",
            "--emit=metadata",
            "--crate-name=sample",
            roots[j] / "test.rs",
            "-o",
            output,
            expected=0 if ok else 1,
        )
        if not ok:
            require(("E0308" if j == 2 else "E0515") in stock.stderr, stock.stderr)
            continue
        rmeta = OUT / f"gpu-{name}/result.rmeta"
        accepted = OUT / f"lib{name}.rmeta"
        shutil.copyfile(rmeta, accepted)
        client = OUT / "client.rs"
        client.write_text(
            "fn main(){ let _: u32 = sample::maximum(sample::value(), 8u32); }"
        )
        run(
            RUSTC,
            "--edition=2021",
            client,
            "--extern",
            f"sample={accepted}",
            "--emit=metadata",
        )
        run(CPU, "metadata", roots[j], f"cpu-{name}", env=POISON)
    run(
        "/usr/bin/python3",
        Path(__file__).with_name("reference.py"),
        *roots[:2],
        cwd=BASE,
        env={"PYTHONPATH": str(BASE / "engine")},
    )
    outputs = []
    for name in names[:2]:
        paths = [OUT / f"{p}{name}/result.rmeta" for p in ["", "gpu-", "cpu-"]]
        hashes = {sha(p) for p in paths}
        require(len(hashes) == 1, hashes)
        outputs.extend(hashes)
    require(len(set(outputs)) == 2, "edit did not affect metadata")
    return outputs


def link(directory):
    libs = []
    for name in CRATES:
        (lib,) = (CONTROL / LIB).glob(f"lib{name}-*.rlib")
        libs.append(lib)
    # Use one coherent system compiler, linker and runtime. In particular
    # never let the Nix development linker inject its own glibc rpath.
    binary = directory / "program"
    run(
        "/usr/bin/cc",
        "-Wl,--gc-sections",
        directory / "result.o",
        *libs,
        "-ldl",
        "-lpthread",
        "-lc",
        "-lgcc_s",
        "-lrt",
        "-lutil",
        "-lm",
        "-o",
        binary,
        env=SYSTEM,
    )
    return binary


def compare_program():
    v = 100 + secrets.randbelow(900000)
    good = stage(
        "program",
        {
            "test.rs": f"""fn main() {{ println!("{{}}", larger(23u32,{v})); }}
fn larger<T: Ord>(x:T, y:T) -> T {{ if x>y {{x}} else {{y}} }}
"""
        },
    )
    lint = stage(
        "lint",
        {
            "test.rs": "#![deny(unused_features)]\n#![feature(coroutines)]\nfn main() {}\n"
        },
    )
    dest = OUT / "native"
    neg = OUT / "lint-bad"
    result = run(GPU, "object", good, dest, lint, neg, env=POISON, expected=1)
    require("declared but not used" in result.stderr, result.stderr)
    rows = stats(result, 2)
    require(rows[0]["status"] == rows[0]["trap"] == "0" and not neg.exists(), rows)
    stock = OUT / "stock-program"
    run(RUSTC, "--edition=2021", "-O", good / "test.rs", "-o", stock)
    rejected = run(
        RUSTC,
        "--edition=2021",
        "-O",
        lint / "test.rs",
        "-o",
        OUT / "stock-bad",
        expected=1,
    )
    require("declared but not used" in rejected.stderr, rejected.stderr)
    require(run(link(dest)).stdout == run(stock).stdout == f"{v}\n", "generic program")
    require([p.name for p in dest.glob("*.o")] == ["result.o"], "object publication")
    return sha(dest / "result.o")


def compare_graph():
    # Keep the frozen sources byte-for-byte, including the dependency.
    root = stage("tiny", {})
    for path in ["bench-input/src/lib.rs", "tiny/src/main.rs"]:
        source = ROOT / "benchmarks" / path
        shutil.copyfile(source, root / source.name)
        require(sha(root / source.name) == sha(source), path)
    dest = OUT / "tiny-result"
    trace = OUT / "graph"
    profile = run(
        "nsys",
        "profile",
        "--sample=none",
        "--cpuctxsw=none",
        "--trace=cuda",
        "--export=sqlite",
        "-o",
        trace,
        "/usr/bin/env",
        *[f"{k}={v}" for k, v in POISON.items()],
        GPU,
        "graph",
        root,
        dest,
    )
    rows = stats(profile, 2)
    require(all(row["status"] == row["trap"] == "0" for row in rows), rows)
    require(int(rows[1]["end_ns"]) <= int(rows[0]["begin_ns"]), rows)
    evidence = check_trace(trace.with_suffix(".sqlite"))
    require(list(dest.iterdir()) == [dest / "result.o"], "unexpected intermediate file")
    native = link(dest)
    # Independent control. The GPU process has exited before any CPU
    # rustc invocation that sees these two sources.
    stock = OUT / "stock-tiny"
    dependency = OUT / "libbench_input.rlib"
    flags = ["--edition=2021", "-O", "-Cembed-bitcode=no"]
    run(
        RUSTC,
        *flags,
        "--crate-name=bench_input",
        "--crate-type=rlib",
        root / "lib.rs",
        "-o",
        dependency,
    )
    run(
        RUSTC,
        *flags,
        "--crate-name=tiny",
        "--extern",
        f"bench_input={dependency}",
        root / "main.rs",
        "-o",
        stock,
    )
    for args, expected in [
        (["0"], 0),
        (["123"], 0),
        (["4096"], 0),
        ([], 101),
        (["invalid"], 101),
    ]:
        actual = run(native, *args, expected=expected)
        control = run(stock, *args, expected=expected)

        def panic(stderr):
            return re.sub(
                r"thread 'main' \(\d+\)", "thread 'main'", stderr.replace(str(root), "")
            )

        require(
            (actual.stdout, panic(actual.stderr))
            == (control.stdout, panic(control.stderr)),
            args,
        )
        if args == ["123"]:
            require(actual.stdout == "7627\n", "tiny result")
    return dict(object=sha(dest / "result.o"), kernels=evidence)


def check_trace(path):
    with sqlite3.connect(path) as db:
        kernels = list(
            db.execute("""select value,start,end,gridX,blockX from CUPTI_ACTIVITY_KIND_KERNEL k
                               join StringIds s on s.id=k.shortName order by start""")
        )
        copies = list(
            db.execute(
                "select start,end,copyKind,bytes from CUPTI_ACTIVITY_KIND_MEMCPY order by start"
            )
        )
    expected = [
        "execute",
        "validate_compilation",
        "simplify",
        "lower_wide",
        "plan",
        "write_object",
    ]
    require([k[0].split("::")[-1] for k in kernels] == expected, kernels)
    begin = kernels[0][1]
    end = kernels[-1][2]
    require(
        any(k == 1 for _, _, k, _ in copies) and any(k == 2 for _, _, k, _ in copies),
        copies,
    )
    require(
        all((b <= begin and k == 1) or (a >= end and k == 2) for a, b, k, _ in copies),
        copies,
    )
    print("kernels", kernels, "copies", copies, flush=True)
    return dict(kernels=kernels, copies=copies)


def safety():
    alias = OUT / "alias"
    alias.symlink_to(OUT, target_is_directory=True)
    for duplicate in ("./shared", alias / "shared"):
        rejection = run(
            GPU,
            "metadata",
            "program",
            "shared",
            "type",
            duplicate,
            expected=2,
            env=POISON,
        )
        require(
            "duplicate output" in rejection.stderr and not (OUT / "shared").exists(),
            rejection,
        )
    invalid = stage("invalid", {"program.idx": "stale", "test.rs": "fn main(){}"})
    target = OUT / "rejected"
    reject = run(GPU, "object", invalid, target, env=POISON, expected=2)
    require("reserved VFS output" in reject.stderr and not target.exists(), reject)
    run(GPU, "--target=arm", invalid, target, expected=2, env=POISON)
    result = run(
        "compute-sanitizer",
        "--tool",
        "memcheck",
        "--error-exitcode",
        "99",
        GPU,
        "object",
        OUT / "program",
        target,
        expected=1,
        env={**SYSTEM, "GUEST_FUEL": "50000"},
    )
    require(
        "ERROR SUMMARY: 0 errors" in result.stderr + result.stdout
        and "trap=6" in result.stderr
        and not target.exists(),
        result,
    )


if __name__ == "__main__":
    module = (BASE / "resident.wasm").read_bytes()
    for executable in (GPU, CPU):
        require(
            executable.read_bytes().count(module) == 1,
            f"guest mismatch in {executable}",
        )
    data = dict(
        compiler=hashlib.sha256(module).hexdigest(),
        launcher=sha(GPU),
        cpu=sha(CPU),
        control=sha(RUSTC),
    )
    data["provenance"] = json.loads(
        run("python3", ROOT / "tools/control.py", "preflight", cwd=ROOT).stdout
    )
    data["metadata"] = compare_metadata()
    data["object"] = compare_program()
    data["graph"] = compare_graph()
    safety()
    print(json.dumps(data))
    (OUT / "evidence.json").write_text(json.dumps(data, indent=2) + "\n")
