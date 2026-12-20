"""TASK-014. Compare matched MIR workers and LLVM with independent C exports."""

import argparse
import itertools
import json
import os
from pathlib import Path
import random
import re
import statistics
import subprocess
import tempfile
import time

from compare import CPU, EVENTS, THREADS, batch, control, oracle, order, run

COUNTS = (1, 16, 256, 4096)
FLAGS = [*oracle.FLAGS, "-Cpanic=abort"]
CPU_MODES = [f"cpu{n}" for n in THREADS]
CLEANUPS = ("reset", "sync-reset")


def fixture(path, names, mutate=None):
    """Keep the body fixed. A separate negative control changes one return value."""
    source = path / ("kernel.rs" if mutate is None else "mutated.rs")
    functions = ["#![no_std]", "fn choose<T: Copy>(b:bool,x:T,y:T)->T { if b {x} else {y} }"]
    for name in names:
        salt = 5 if name == mutate else 3
        functions.append(f'#[no_mangle] pub extern "C" fn {name}(x:u64,n:u64)->u64 '
                         f'{{ choose(x<n, x+{salt}, n-2) }}')
    source.write_text("\n".join(functions))
    return source


def driver(path, names, env):
    code = ['#include <stdint.h>', '#include <stdio.h>',
            'typedef uint64_t fn(uint64_t, uint64_t);']
    code.extend(f'extern fn {name};' for name in names)
    code.append("static fn *const functions[] = {" + ",".join(names) + "};")
    code.append(r"""
int main(void) {
    const uint64_t pairs[][2] = {{0, 0}, {0, 1}, {9, 10}, {12, 4},
                                 {UINT64_MAX-1, UINT64_MAX}, {UINT64_MAX, 0}};
    int failures = 0;
    for (unsigned i = 0; i < sizeof(functions)/sizeof(*functions); ++i) {
        for (unsigned j = 0; j < sizeof(pairs)/sizeof(*pairs); ++j) {
            uint64_t x = pairs[j][0], n = pairs[j][1];
            if (functions[i](x,n) != (x < n ? x+3 : n-2)) {
                printf("%u %u\n", i, j);
                failures = 1;
            }
        }
    }
    return failures;
}
""")
    source = path / "driver.c"
    source.write_text("\n".join(code))
    run(["cc", "-c", source, "-o", path / "driver.o"], path / "driver.stderr", env)


def verify(obj, names, env, mutate=None):
    symbols = control.output("readelf", "-Ws", obj)
    exports = re.findall(r"FUNC\s+GLOBAL\s+DEFAULT\s+\d+\s+(\S+)", symbols)
    if sorted(exports) != names:
        raise RuntimeError(f"{obj}: unexpected export set")
    binary = obj.with_suffix(".bin")
    result = subprocess.run([binary], env=env, capture_output=True, timeout=5)
    expected = b"" if mutate is None else f"{mutate} 1\n{mutate} 2\n{mutate} 4\n".encode()
    if (result.returncode != int(mutate is not None) or result.stdout != expected
            or result.stderr):
        raise RuntimeError(f"{obj}: native verification failed {result!r}")


def link(obj, env):
    _, ms = run(["cc", obj.parent / "driver.o", obj, "-o", obj.with_suffix(".bin")],
                obj.with_suffix(".link"), env)
    return ms


def replay(path, source, modes, rng, flags):
    request = path / "input.mir"
    obj = path / "expected.o"
    capture = path / "capture"
    capture.write_text('#!/bin/sh\ntee "$RAW" | "$CLIENT"\n')
    capture.chmod(0o700)
    run([batch.RUSTC, *flags, source, "-o", obj], path / "capture.stderr",
        dict(modes["warm"], RUSTC_GPU_BACKEND=str(capture), RAW=str(request),
             CLIENT=str(batch.CLIENT)))
    raw, expected = request.read_bytes(), obj.read_bytes()
    times = {}
    workers = CPU_MODES + ["warm"]
    for name in rng.sample(workers, len(workers)):
        worker = EVENTS if name == "warm" else CPU
        result, _ = run([worker, "--replay"], path / f"{name}.replay", modes[name], raw)
        values = re.findall(rb"execute_us=([0-9.]+)", result.stderr)
        if result.stdout != expected or len(values) != 32:
            raise RuntimeError(f"{obj}: {name} replay failed")
        times[name] = statistics.median(map(float, values[1:]))
    return dict(mir_sha256=batch.digest(request), object_sha256=batch.digest(obj),
                source_sha256=batch.digest(source), mir_bytes=len(raw),
                object_bytes=len(expected), execution_us=times)


def shutdown(path, modes, rng):
    """Measure post-flush time through parent wait on identical captured requests."""
    data = (path / "input.mir").read_bytes()
    expected = (path / "expected.o").read_bytes()
    variants = ("cold", *CLEANUPS)
    sequences = list(itertools.permutations(variants)) * 2
    rng.shuffle(sequences)
    rows = {name: [] for name in variants}
    with (path / "shutdown.jsonl").open("x", buffering=1) as log:
        for i, sequence in enumerate([variants, *sequences]):
            for mode in sequence:
                start = time.monotonic_ns()
                with subprocess.Popen([batch.FRESH], env=modes[mode], stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
                    try:
                        out, err = child.communicate(data, timeout=30)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.communicate()
                        raise
                    end = time.monotonic_ns()
                    if child.returncode or out != expected:
                        raise RuntimeError(f"Bad worker replay: {err!r}")
                stats = dict(re.findall(rb"(\w+)=([\w.-]+)", err))
                if stats[b"cleanup"].decode() != modes[mode].get("GPU_CLEANUP", "default"):
                    raise RuntimeError(f"Wrong cleanup mode: {err!r}")
                flushed = int(stats[b"flushed_ns"])
                if not start < flushed < end:
                    raise RuntimeError("Parent and worker clocks do not agree")
                row = {key.decode(): float(value) for key, value in stats.items() if key.endswith(b"_us")}
                row.update(wall_us=(end-start)/1000, tail_us=(end-flushed)/1000)
                print(json.dumps(dict(mode=mode, trial=i, pid=child.pid, **row)), file=log)
                if i:
                    rows[mode].append(row)
    return {name: {key: statistics.median(row[key] for row in values) for key in values[0]}
            for name, values in rows.items()}


def reduce_samples(samples, rng):
    output = {}
    for key in ("pack_ms", "compile_ms", "linked_ms"):
        medians = {mode: statistics.median(rows) for mode, rows in samples[key].items()}
        best = min(CPU_MODES, key=medians.get)
        ratios = {}
        for ref in dict.fromkeys([best, "cpu8"] + (["llvm"] if key != "pack_ms" else [])):
            for gpu in ("warm", "cold"):
                ratios[f"{ref}/{gpu}"] = paired(samples[key], ref, gpu, rng)
        for mode in CLEANUPS:
            if mode in medians:
                ratios[f"cold/{mode}"] = paired(samples[key], "cold", mode, rng)
        output[key] = dict(medians=medians, best_flat=best, ratios=ratios)
    return output


def paired(samples, ref, mode, rng):
    ratio = [c/g for c, g in zip(samples[ref], samples[mode], strict=True)]
    boot = sorted(statistics.median(rng.choices(ratio, k=len(ratio))) for _ in range(10_000))
    return dict(median=statistics.median(ratio), ci95=[boot[249], boot[9749]])


def sweep(path, count, env, rng, flags, cleanup):
    names = [f"root{i:04}" for i in range(count)]
    source = fixture(path, names)
    driver(path, names, env)
    modes = {f"cpu{n}": dict(env, FLAT_THREADS=str(n), RUSTC_GPU_BACKEND=str(CPU))
             for n in THREADS}
    modes.update(warm=dict(env, RUSTC_GPU_BACKEND=str(batch.CLIENT)),
                 cold=dict(env, RUSTC_GPU_BACKEND=str(batch.FRESH)), llvm=env)
    if cleanup:
        modes.update({name: dict(modes["cold"], GPU_CLEANUP=name) for name in CLEANUPS})
    summary = replay(path, source, modes, rng, flags)
    samples = {key: {} for key in ("pack_ms", "compile_ms", "linked_ms")}
    with (path / "trials.jsonl").open("x", buffering=1) as log:
        for i, sequence in enumerate(order(list(modes), rng)):
            for mode in sequence:
                obj = path / f"{mode}-{i}.o"
                compiler = control.RUSTC if mode == "llvm" else batch.RUSTC
                result, ms = run([compiler, *flags, source, "-o", obj], obj.with_suffix(".stderr"),
                                 modes[mode])
                row = dict(compile_ms=ms, linked_ms=ms + link(obj, env))
                digest = batch.digest(obj)
                if mode != "llvm":
                    if digest != summary["object_sha256"]:
                        raise RuntimeError(f"GPU and CPU bytes differ for {obj}")
                    row["pack_ms"] = int(re.search(rb"pack_to_object_ns=(\d+)", result.stderr)[1])/1e6
                verify(obj, names, env)
                print(json.dumps(dict(mode=mode, trial=i, sha256=digest, **row)), file=log)
                if i:
                    for key, value in row.items():
                        samples[key].setdefault(mode, []).append(value)
    # The oracle must catch this edit, with *only* its three true-arm calls failing.
    index = count // 2
    changed = fixture(path, names, names[index])
    obj = path / "mutated.o"
    run([batch.RUSTC, *flags, changed, "-o", obj], path / "mutated.stderr", modes["warm"])
    link(obj, env)
    verify(obj, names, env, index)
    if cleanup:
        summary["shutdown"] = shutdown(path, modes, rng)
    return dict(summary, mutation_detected=index, **reduce_samples(samples, rng))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs-frontend", type=int, help="Override rustc frontend jobs for all modes")
    parser.add_argument("--opt-level", type=int, choices=[0, 3], help="Override rustc optimization")
    parser.add_argument("--cleanup", action="store_true", help="Compare cold shutdown at 4096 exports")
    args = parser.parse_args()
    jobs = args.jobs_frontend
    flags = FLAGS.copy()
    if args.opt_level is not None:
        flags.append(f"-Copt-level={args.opt_level}")
    if jobs is not None:
        if jobs < 1:
            parser.error("--jobs-frontend must be positive")
        flags += ["-Zunstable-options", f"--jobs-frontend={jobs}"]
    for key in ("RUSTC_GPU_BACKEND", "RUSTC_GPU_RLIB", "GPU_CLEANUP", "GPU_BATCH_ORIGINAL_SELECTOR"):
        os.environ.pop(key, None)
    root = Path(tempfile.mkdtemp(prefix="scale-", dir=batch.RUNS))
    print(root, flush=True)
    metadata = batch.manifest()
    metadata.update(flat_sources=control.tree_digest(Path(__file__).parent, ["."]),
                    cpu=batch.digest(CPU), probe=batch.digest(EVENTS), flags=flags,
                    cxx=control.output("g++", "--version").splitlines()[0],
                    cc=control.output("cc", "--version").splitlines()[0],
                    threads=THREADS, exports=COUNTS, cleanup=args.cleanup)
    (root / "manifest.json").write_text(json.dumps(metadata, indent=2))
    rng = random.Random(batch.SEED)
    summary = {}
    with batch.worker(root, "immediate", 1, 0, summary) as env:
        for count in COUNTS:
            path = root / str(count)
            path.mkdir()
            summary[count] = sweep(path, count, env, rng, flags, args.cleanup and count == max(COUNTS))
            print(count, summary[count]["pack_ms"], flush=True)
            (path / "summary.json").write_text(json.dumps(summary[count], indent=2))
    (root / "summary.json").write_text(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
