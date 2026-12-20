"""Frozen inputs and untimed correctness checks for the GX10 build experiments."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "benchmarks"
JOBS = 8


def digest():
    result = hashlib.sha256()
    for path in sorted(SUITE.rglob("*")):
        if path.is_file() and path.name != "README.md":
            result.update(path.relative_to(SUITE).as_posix().encode() + b"\0")
            result.update(hashlib.sha256(path.read_bytes()).digest())
    return result.hexdigest()


def cases():
    expected = (ROOT / "tools/corpus.sha256").read_text().strip()
    if digest() != expected:
        raise SystemExit("Benchmark inputs changed. Check benchmarks/ against the frozen revision.")
    return json.loads((SUITE / "cases.json").read_text())


def build_command(name, profile):
    return ["cargo", "build", "--frozen", "--jobs", str(JOBS), "--profile", profile,
            "--package", name, "--message-format=json-render-diagnostics"]


def build_env(target):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("CARGO_PROFILE_", "CARGO_BUILD_", "CARGO_TARGET_"))}
    for key in ("CARGO_ENCODED_RUSTFLAGS", "CARGO_INCREMENTAL", "RUSTC_WRAPPER",
                "RUSTC_WORKSPACE_WRAPPER"):
        env.pop(key, None)
    return dict(env, CARGO_TARGET_DIR=str(target), RUSTFLAGS="")


def edit(work, name, scenario):
    """Apply exactly one edit to a freshly primed workspace. Return the output delta."""
    if scenario == "leaf":
        path = work / name / "src/main.rs"
        old, new, delta = "value + u64::", "value + 7 + u64::", 7
    elif scenario == "public":
        path = work / "bench-input/src/lib.rs"
        old, new, delta = "BIAS: u32 = 1", "BIAS: u16 = 10", 9
    else:
        raise ValueError(f"Unknown edit {scenario}")
    source = path.read_text()
    if source.count(old) != 1:
        raise SystemExit(f"{path}: expected exactly one edit site for {scenario}")
    path.write_text(source.replace(old, new))
    return delta


def check_output(binary, args, expected):
    result = subprocess.run([binary, *args], capture_output=True, check=True, timeout=30)
    if result.stdout != f"{expected}\n".encode() or result.stderr:
        raise SystemExit(f"{binary}: expected {expected}, got {result.stdout!r}, {result.stderr!r}")


def check_build(work, target, name, args, expected, scenario):
    proc = subprocess.run(build_command(name, "dev"), cwd=work, env=build_env(target),
                          stdout=subprocess.PIPE, check=True)
    rebuilt = {m["target"]["name"] for m in map(json.loads, proc.stdout.splitlines())
               if m["reason"] == "compiler-artifact" and not m["fresh"]}
    expected_rebuilds = {"noop": set(), "leaf": {name}, "public": {name, "bench_input"}}
    if scenario == "clean":
        if name not in rebuilt:
            raise SystemExit(f"{name}: missing clean build")
    elif rebuilt != expected_rebuilds[scenario]:
        raise SystemExit(f"{name}: {scenario} expected {expected_rebuilds[scenario]}, got {rebuilt}")
    check_output(target / "debug" / name, args, expected)


def verify(name, args, expected):
    for scenario in ("leaf", "public"):
        with tempfile.TemporaryDirectory() as temp:
            work = shutil.copytree(SUITE, Path(temp) / "workspace")
            target = Path(temp) / "target"
            check_build(work, target, name, args, expected, "clean")
            check_build(work, target, name, args, expected, "noop")
            updated = expected + edit(work, name, scenario)
            check_build(work, target, name, args, updated, scenario)
            check_build(work, Path(temp) / "reference", name, args, updated, "clean")
        print(f"{name}: clean {expected}, no-op, {scenario} and clean reference {updated} OK", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "verify"])
    action = parser.parse_args().action
    inputs = cases()
    if action == "prepare":
        subprocess.run(["cargo", "fetch", "--locked"], cwd=SUITE, check=True)
    else:
        for package, (arguments, output) in inputs.items():
            verify(package, arguments, output)
