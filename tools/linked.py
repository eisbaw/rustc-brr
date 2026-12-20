"""Paired, optimized compile-through-link trials on the supported AArch64 kernels."""

import argparse
from itertools import permutations
import json
import os
from pathlib import Path
import random
import re
from statistics import median
import subprocess
import sys
import tempfile
import time

import baseline
import control
import oracle

ROOT = control.ROOT
sys.path.insert(0, str(ROOT / "candidates/flat-cpu"))
from compare import batch, tree

MODES = ("llvm", "fresh", "warm", "original")
FLAGS = [*oracle.FLAGS, "-Cpanic=abort", "-Copt-level=3", "-Clto=off"]
DRIVER = ROOT / "tools/oracle/runtime.rs"
CALLS = 500_000


def timed(command, env, log):
    """Measure one command and its children, retaining output even on failure."""
    with log.open("xb") as err:
        start = time.monotonic_ns()
        with subprocess.Popen(command, env=env, stderr=err) as child:
            _, status, usage = os.wait4(child.pid, 0)
            end = time.monotonic_ns()
            child.returncode = os.waitstatus_to_exitcode(status)
        if child.returncode:
            raise RuntimeError(f"{command} exited {child.returncode}: {log}")
    return dict(wall_ms=(end-start)/1e6, cpu_ms=1000*(usage.ru_utime+usage.ru_stime),
                maxrss_kib=usage.ru_maxrss)


def trial(path, mode, env, index, runner):
    binary = path / f"{mode}-{index}"
    obj = binary.with_suffix(".o")
    log = binary.with_suffix(".compile")
    rustc, buildenv = control.RUSTC, os.environ
    if mode != "llvm":
        rustc = batch.RUSTC
        worker = batch.FRESH if mode == "fresh" else batch.CLIENT
        buildenv = dict(env, RUSTC_GPU_BACKEND=str(worker))
        if mode == "original":
            buildenv["GPU_BATCH_ORIGINAL_SELECTOR"] = "1"
    compile_args = [rustc, *FLAGS, path / "kernel.rs", "-o", obj]
    link_args = [control.RUSTC, "--edition=2021", "-O", DRIVER, f"-Clink-arg={obj}", "-o", binary]
    start = time.monotonic_ns()
    compile_result = timed(compile_args, buildenv, log)
    link = timed(link_args, os.environ, binary.with_suffix(".link"))
    total = (time.monotonic_ns() - start) / 1e6
    row = dict(index=index, mode=mode, build_ms=total, object_ms=compile_result["wall_ms"],
               driver_link_ms=link["wall_ms"], cpu_ms=compile_result["cpu_ms"]+link["cpu_ms"],
               peak_kib=max(compile_result["maxrss_kib"], link["maxrss_kib"]),
               obj_bytes=obj.stat().st_size, exe_bytes=binary.stat().st_size,
               object_sha256=batch.digest(obj))
    diagnostics = log.read_text()
    assembly = control.output("objdump", "-dr", obj)
    binary.with_suffix(".asm").write_text(assembly)
    symbols = control.output("readelf", "-Ws", obj)
    row.update(entry_bytes=int(re.search(r"\s(\d+) FUNC\s+GLOBAL\s+DEFAULT\s+\d+ gpu_entry$", symbols, re.M)[1]),
               calls=assembly.count("R_AARCH64_CALL26"),
               text_bytes=int(control.output("size", obj).splitlines()[1].split()[0]))
    if mode == "original":
        if "GPU original selector" not in diagnostics or not row["calls"]:
            raise RuntimeError(f"Original selector missing for {obj}")
    if mode in ("fresh", "warm") and (row["calls"] or "csel" not in assembly):
        raise RuntimeError(f"Expected an inlined conditional select for {obj}")
    if mode != "llvm":
        timing = re.search(r"GPU object=\d+ total=([\d.]+)(ns|µs|ms|s)", diagnostics)
        if not timing:
            raise RuntimeError(f"No GPU dispatch for {obj}")
        row["backend_ms"] = float(timing[1]) * {"ns": 1e-6, "µs": .001, "ms": 1, "s": 1000}[timing[2]]
        if mode == "fresh":
            row["setup_ms"] = float(re.search(r"setup_us=([\d.]+)", diagnostics)[1])/1000
        else:
            row["nonce"] = int(re.search(r"GPU batch nonce=(\d+)", diagnostics)[1])
    run = subprocess.run([*runner, binary, str(CALLS)], check=True, capture_output=True, timeout=10)
    if run.stderr:
        raise RuntimeError(run.stderr)
    checksum, ns = map(int, run.stdout.split())
    row.update(checksum=checksum, runtime_ms=ns/1e6)
    return row


def verify(group):
    if len({r["checksum"] for r in group.values()}) != 1:
        raise RuntimeError(f"Native answers disagree: {group}")
    if group["fresh"]["object_sha256"] != group["warm"]["object_sha256"]:
        raise RuntimeError(f"GPU workers disagree: {group}")


def ratio(pairs, numerator, denominator, metric, rng):
    ratios = [r[numerator][metric]/r[denominator][metric] for r in pairs]
    boot = sorted(median(rng.choices(ratios, k=len(ratios))) for _ in range(10_000))
    return dict(median=median(ratios), ci95=[boot[249], boot[9749]])


def measure(path, env, rng, runner):
    order = list(permutations(MODES))
    rng.shuffle(order)
    pairs = []
    with (path / "samples.jsonl").open("x", buffering=1) as log:
        for i, sequence in enumerate([MODES, *order]):
            group = {}
            for mode in sequence:
                row = trial(path, mode, env, i, runner)
                print(json.dumps(row), file=log)
                group[mode] = row
            verify(group)
            if i:
                pairs.append(group)
    result = {}
    for mode in MODES:
        numbers = {k: median(p[mode][k] for p in pairs) for k in pairs[0][mode]
                   if k.endswith(("_ms", "_kib", "_bytes"))}
        result[mode] = numbers
        if mode != "llvm":
            numbers["speedup"] = ratio(pairs, "llvm", mode, "build_ms", rng)
            numbers["runtime_ratio"] = ratio(pairs, mode, "llvm", "runtime_ms", rng)
    result["fresh_over_warm"] = ratio(pairs, "fresh", "warm", "build_ms", rng)
    for metric in ("build_ms", "runtime_ms"):
        result["original_over_warm_" + metric] = ratio(pairs, "original", "warm", metric, rng)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-cpu", type=int, help="Pin only the native test process to this CPU")
    cpu = parser.parse_args().runtime_cpu
    affinity = sorted(os.sched_getaffinity(0))
    if cpu is not None and cpu not in affinity:
        parser.error(f"CPU {cpu} unavailable. Allowed CPUs are {affinity}")
    runner = [] if cpu is None else ["taskset", "-c", str(cpu)]
    os.environ.pop("RUSTC_GPU_BACKEND", None)
    os.environ.pop("GPU_BATCH_SOCKET", None)
    os.environ.pop("GPU_BATCH_ORIGINAL_SELECTOR", None)
    out = Path(tempfile.mkdtemp(prefix="linked-", dir=batch.RUNS))
    print(out, flush=True)
    inputs = {"pilot": (DRIVER.parent/"kernel.rs").read_text(), "tree": tree()}
    for name, source in inputs.items():
        (out/name).mkdir()
        (out/name/"kernel.rs").write_text(source)
    manifest = batch.manifest()
    manifest.update(flags=FLAGS, calls=CALLS, linked_modes=MODES, snapshot=baseline.snapshot(),
                    runtime_cpu=cpu, inherited_affinity=affinity,
                    inputs={k: batch.digest(out/k/"kernel.rs") for k in inputs},
                    driver=batch.digest(DRIVER), harness=batch.digest(Path(__file__)))
    (out/"manifest.json").write_text(json.dumps(manifest, indent=2))
    result = {}
    rng = random.Random(batch.SEED)
    with batch.worker(out, "service", 1, 0, result) as env:
        for name in inputs:
            result[name] = measure(out/name, env, rng, runner)
    result["snapshot_after"] = baseline.snapshot()
    (out/"results.json").write_text(json.dumps(result, indent=2))
    del result["snapshot_after"]
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
