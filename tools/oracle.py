"""Differential AArch64 oracle for the first resident-mir program."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import re
import shlex
import shutil
import subprocess
import tempfile

import control

FORK = control.FORK / "build/host/stage1/bin/rustc"
FLAGS = ["--edition=2021", "--crate-type=lib", "--emit=obj", "-Coverflow-checks=no",
         "-Cdebuginfo=0", "-Zvalidate-mir=no"]
SEED = 520023
MAX = 2**64 - 1


def compiler_identity(rustc):
    root = rustc.parents[1]
    return {"version": control.output(rustc, "-Vv"),
            "revision": control.output("git", "rev-parse", "HEAD", cwd=root.parents[2]),
            "sha256": control.tree_digest(root, ["bin/rustc", *root.glob("lib/librustc_driver*.so")])}


def invoke(*command, backend=None, allow_failure=False, timeout=60):
    env = os.environ.copy()
    env.pop("RUSTC_GPU_BACKEND", None)
    if backend:
        env["RUSTC_GPU_BACKEND"] = str(backend)
    with open("commands.sh", "a") as log:
        prefix = f"RUSTC_GPU_BACKEND={shlex.quote(str(backend))} " if backend else ""
        print(prefix + shlex.join(map(str, command)), file=log)
    result = subprocess.run(command, env=env, capture_output=True, timeout=timeout)
    if not allow_failure:
        if result.returncode:
            raise SystemExit(result.stderr.decode(errors="replace") or str(result))
        return result.stdout.decode()
    return result


def compile_object(rustc, source, obj, backend=None, reject=False):
    panic = "unwind" if source == "unwind.rs" else "abort"
    result = invoke(rustc, *FLAGS, "-Cpanic=" + panic, source, "-o", obj,
                    backend=backend, allow_failure=True)
    Path(obj + ".stderr").write_bytes(result.stderr)
    if reject:
        error = result.stderr.lower()
        if (result.returncode != 1 or Path(obj).exists() or b"gpu" not in error
                or b"unsupported" not in error or b"internal compiler error" in error):
            raise SystemExit(f"{source}: expected unsupported GPU diagnostic, exit 1 and no object. "
                             f"Got exit {result.returncode}, see {obj}.stderr")
    elif result.returncode or not Path(obj).is_file():
        raise SystemExit(f"{source}: compile failed, see {obj}.stderr")


def function(name):
    for label in ("gpu_entry", "step", "choose"):
        if label in name:
            return label
    raise SystemExit(f"Unexpected function {name}")


def check_object(obj):
    symbols = invoke("readelf", "-Ws", obj)
    Path(obj + ".symbols").write_text(symbols)
    exports = re.findall(r"FUNC\s+GLOBAL\s+DEFAULT\s+\d+\s+(\S+)", symbols)
    if exports != ["gpu_entry"]:
        raise SystemExit(f"{obj}: unexpected exported functions {exports}")
    text = invoke("objdump", "-dr", obj)
    Path(obj + ".asm").write_text(text)
    edges = []
    caller = call_offset = None
    for line in text.splitlines():
        if match := re.match(r"[0-9a-f]+ <(.+)>:", line):
            caller = function(match[1])
        elif match := re.match(r"\s*([0-9a-f]+):\s+[0-9a-f]+\s+bl\s+", line):
            call_offset = int(match[1], 16)
        elif match := re.match(r"\s*([0-9a-f]+):\s+R_AARCH64_CALL26\s+(\S+)", line):
            if int(match[1], 16) != call_offset or re.search(r"[+-]", match[2]):
                raise SystemExit(f"{obj}: bad BL relocation {line}")
            edges.append((caller, function(match[2])))
            call_offset = None
    if sorted(edges) != [("gpu_entry", "step"), ("step", "choose")]:
        raise SystemExit(f"{obj}: wrong CALL26 edges {edges}")


def cases():
    rng = random.Random(SEED)
    for x in (0, 1, 9, 10, 11, 2**63 - 1, 2**63, MAX - 1, MAX):
        for n in (0, 1, 2, 17):
            yield x, n
    for _ in range(32):
        yield rng.getrandbits(64), rng.randrange(257)


def run_case(binary, x, n):
    try:
        run = invoke("./" + binary, str(x), str(n), allow_failure=True, timeout=3)
        return run.returncode, run.stdout, run.stderr
    except subprocess.TimeoutExpired:
        return "timeout", b"", b""


def compare(name, expected):
    invoke(control.RUSTC, "--edition=2021", "driver.rs", "-Clink-arg=" + name + ".o", "-o", name)
    for x, n, value in expected:
        result = run_case(name, x, n)
        if result != (0, f"{value}\n".encode(), b""):
            Path("reproduce.sh").write_text(f"./{name} {x} {n}\n")
            raise SystemExit(f"{name}({x}, {n}): expected {value}, got {result!r}")


def pilot(increment):
    for x, n in cases():
        value = x
        for _ in range(n):
            value = value + increment if value < 10 else value - 2
        yield x, n, value


def check_pilot(source, increment, backend, mutate):
    stem = Path(source).stem
    reference, candidate = stem + "-reference", stem + "-candidate"
    compile_object(control.RUSTC, source, reference + ".o")
    check_object(reference + ".o")
    compare(reference, pilot(increment))
    if mutate:
        Path("perturbed.rs").write_text(Path(source).read_text().replace("x + 3", "x + 4"))
        source = "perturbed.rs"
    capture = Path("worker.o")
    capture.unlink(missing_ok=True)
    obj = candidate + ".o"
    compile_object(FORK, source, obj, backend)
    if backend:
        if not capture.is_file() or capture.read_bytes() != Path(obj).read_bytes():
            raise SystemExit("Candidate object differs from worker output or worker never ran")
        capture.rename(stem + "-worker.o")
    check_object(obj)
    compare(candidate, pilot(increment))


def main(args):
    directory = control.ROOT / "runs/oracle"
    directory.mkdir(parents=True, exist_ok=True)
    os.chdir(tempfile.mkdtemp(dir=directory))
    print(f"Oracle artifacts: {Path.cwd()}", flush=True)
    for source in Path(__file__).resolve().with_name("oracle").glob("*.rs"):
        shutil.copy(source, ".")
    shutil.copy("kernel.rs", "unwind.rs")
    env = {"seed": SEED, "control": compiler_identity(control.RUSTC), "fork": compiler_identity(FORK),
           "worker": str(args.worker) if args.worker else None, "mutate": args.mutate}
    backend = None
    if args.worker:
        env["worker_sha256"] = hashlib.sha256(args.worker.read_bytes()).hexdigest()
        backend = Path.cwd() / "observe"
        # Preserve the worker's exit status and exact output to catch silent LLVM fallback.
        backend.write_text("#!/usr/bin/env bash\nset -eo pipefail\n"
                           + shlex.quote(str(args.worker)) + ' "$@" | tee '
                           + shlex.quote(str(Path.cwd() / "worker.o")) + "\n")
        backend.chmod(0o755)
    Path("identity.json").write_text(json.dumps(env, indent=2))
    Path("commands.sh").write_text("unset RUSTC_GPU_BACKEND\n")
    for name, result in (("aggregate", 10), ("memory", 13), ("drop", 14), ("unwind", 8)):
        source = name + ".rs"
        compile_object(control.RUSTC, source, name + ".o")
        compare(name, [(3, 10, result)])
        if backend:
            compile_object(FORK, source, name + "-gpu.o", backend, reject=True)

    check_pilot("kernel.rs", 3, backend, args.mutate)
    if args.mutate:
        raise SystemExit("Perturbation went undetected")
    # A worker returning a cached object irrespective of its input must fail here.
    Path("variant.rs").write_text(Path("kernel.rs").read_text().replace("x + 3", "x + 7"))
    check_pilot("variant.rs", 7, backend, False)
    mode = "worker with 4 explicit rejections" if backend else "CPU only, GPU acceptance pending"
    print(f"PASS ({mode}): 2 kernels × {len(list(cases()))} ABI inputs, 4 call edges, 4 control fixtures")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", type=Path, help="Require a GPU worker and explicit rejections")
    parser.add_argument("--mutate", action="store_true", help="Intentionally fail on changed arithmetic")
    options = parser.parse_args()
    if options.worker:
        options.worker = options.worker.resolve(strict=True)
    main(options)
