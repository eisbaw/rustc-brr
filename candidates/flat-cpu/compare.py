"""Compare matched object builds and replay captured MIR without rustc or transport."""

import json
import os
from pathlib import Path
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "candidates/crate-batch"))
import measure as batch
import control
import oracle

CPU = batch.RUNS / "flat-worker"
EVENTS = batch.RUNS / "flat-events"
THREADS = (1, 2, 4, 8)


def tree():
    """Fifteen leaves/internal nodes and an exported root, at the format limit."""
    functions = ["#![no_std]"]
    for i in range(15):
        body = (f"f{2*i+1}(x,n) + f{2*i+2}(x,n)" if i < 7
                else f"if x < n {{ x + {i} }} else {{ n - {i} }}")
        functions.append(f"fn f{i}(x:u64,n:u64)->u64 {{ {body} }}")
    functions.append('#[no_mangle] pub extern "C" fn gpu_entry(x:u64,n:u64)->u64 { f0(x,n) }')
    return "\n".join(functions)


def run(command, path, env, data=None):
    start = time.monotonic_ns()
    result = subprocess.run(command, input=data, capture_output=True, env=env, timeout=30)
    elapsed = (time.monotonic_ns() - start) / 1e6
    path.write_bytes(result.stderr)
    result.check_returncode()
    return result, elapsed


def order(modes, rng):
    # Each mode occupies every position once per cyclic block. Reversing
    # the complete block balances each pair's relative order as well.
    block = [modes[i:] + modes[:i] for i in range(len(modes))]
    trials = block + [row[::-1] for row in block]
    rng.shuffle(trials)
    return [modes] + trials


def timings(path, env, rng):
    source = path / "kernel.rs"
    capture = path / "capture"
    capture.write_text('#!/bin/sh\ntee "$RAW" | "$CLIENT"\n')
    capture.chmod(0o700)
    request = path / "input.mir"
    obj = path / "expected.o"
    args = [*oracle.FLAGS, "-Cpanic=abort", source, "-o"]
    run([batch.RUSTC, *args, obj], path / "capture.stderr",
        dict(env, RUSTC_GPU_BACKEND=str(capture), RAW=str(request), CLIENT=str(batch.CLIENT)))
    raw, expected = request.read_bytes(), obj.read_bytes()
    modes = {f"cpu{n}": dict(env, FLAT_THREADS=str(n), RUSTC_GPU_BACKEND=str(CPU))
             for n in THREADS}
    modes["gpu"] = dict(env, RUSTC_GPU_BACKEND=str(batch.CLIENT))
    summary = {"mir_sha256": batch.digest(request), "elf_sha256": batch.digest(obj),
               "object_bytes": len(expected), "source_sha256": batch.digest(source)}
    for name in rng.sample(list(modes), len(modes)):
        worker = EVENTS if name == "gpu" else CPU
        replay, _ = run([worker, "--replay"], path / f"{name}.replay", modes[name], raw)
        if replay.stdout != expected:
            raise RuntimeError(f"{name} replay differs from the GPU object")
        times = [float(t) for t in re.findall(rb"execute_us=([0-9.]+)", replay.stderr)]
        if len(times) != 32:
            raise RuntimeError("missing replay timings")
        summary[name] = dict(execution_us=statistics.median(times[1:]))

    modes["llvm"] = env
    summary["llvm"] = {}
    samples = {name: [] for name in modes}
    with (path / "trials.jsonl").open("x", buffering=1) as log:
        for i, sequence in enumerate(order(list(modes), rng)):
            for name in sequence:
                rustc = control.RUSTC if name == "llvm" else batch.RUSTC
                obj = path / f"{name}-{i}.o"
                _, ms = run([rustc, *args, obj], obj.with_suffix(".stderr"), modes[name])
                if name != "llvm" and obj.read_bytes() != expected:
                    raise RuntimeError(f"mismatched object {obj}")
                print(json.dumps({"mode": name, "iteration": i, "wall_ms": ms,
                                  "sha256": batch.digest(obj)}), file=log)
                if i:
                    samples[name].append(ms)
    for name, times in samples.items():
        ratio = [t/g for t, g in zip(times, samples["gpu"])]
        boot = sorted(statistics.median(rng.choices(ratio, k=len(ratio))) for _ in range(10_000))
        summary[name].update(compile_ms=statistics.median(times),
                             paired_cpu_over_gpu=statistics.median(ratio),
                             ci95=[boot[249], boot[9749]])
    # Link the two unique object implementations and check the same program inputs.
    for name in ("llvm", "gpu"):
        binary = path / name
        command = [control.RUSTC, "--edition=2021", ROOT / "tools/oracle/driver.rs",
                   f"-Clink-arg={path / (name+'-1.o')}", "-o", binary]
        _, ms = run(command, path / f"{name}.link", env)
        summary[name]["driver_and_link_once_ms"] = ms
        for x, n in oracle.cases():
            result = subprocess.check_output([binary, str(x), str(n)], timeout=3)
            if name == "llvm":
                (path / f"{x}-{n}.ref").write_bytes(result)
            elif result != (path / f"{x}-{n}.ref").read_bytes():
                raise RuntimeError(f"{path}: mismatch on {x}, {n}")
    return summary


def main():
    os.environ.pop("RUSTC_GPU_BACKEND", None)
    path = Path(tempfile.mkdtemp(prefix="flat-", dir=batch.RUNS))
    print(path, flush=True)
    manifest = batch.manifest()
    manifest.update(flat_sources=control.tree_digest(Path(__file__).parent, ["."]),
                    cpu=batch.digest(CPU), probe=batch.digest(EVENTS),
                    cxx=control.output("g++", "--version").splitlines()[0],
                    flags=oracle.FLAGS + ["-Cpanic=abort"], threads=THREADS)
    (path / "manifest.json").write_text(json.dumps(manifest, indent=2))
    subprocess.run(["just", "oracle", "--worker", CPU], check=True,
                   env=dict(os.environ, FLAT_THREADS="4"))
    rng = random.Random(batch.SEED)
    summary = {}
    with batch.worker(path, "immediate", 1, 0, summary) as env:
        for case, source in [("pilot", (ROOT / "tools/oracle/kernel.rs").read_text()),
                             ("tree", tree())]:
            (path / case).mkdir()
            (path / case / "kernel.rs").write_text(source)
            summary[case] = timings(path / case, env, rng)
    report = json.dumps(summary, indent=2)
    (path / "summary.json").write_text(report)
    print(report)


if __name__ == "__main__":
    main()
