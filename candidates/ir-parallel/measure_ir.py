"""Check pre-pruning interference, then measure unobserved, integrated native code."""
import hashlib
import json
import os
from pathlib import Path
import random
import re
from statistics import median
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "candidates/unit-parallel"))
import measure_units as units
from compare import CPU, EVENTS, batch, run
import baseline
import linked
import real_rust
import scale

IR = ("serial", "lanes")


def facts(log, parallel):
    """Parse every row. Exclude only the algorithm ID and iteration count from parity."""
    rows, iterations = [], []
    for line in log.splitlines():
        if line.startswith(b"facts "):
            index, definition, ty, path, passes, n, k, folds, dead, colors, *state = map(int, line.split()[1:])
            if (index != len(rows) or not passes or path != parallel or not 1 <= k <= 32
                    or not 1 <= n <= 256 or len(state) != 2 * (n + k)):
                raise RuntimeError(f"Bad IR probe at {index}")
            rows.append((definition, ty, n, k, folds, dead, colors, *state))
            iterations.append(passes)
    if not rows:
        raise RuntimeError("Missing IR facts")
    return rows, iterations


def compare(reference, measured):
    if len(reference) != len(measured):
        raise RuntimeError("Missing instance")
    for i, (expected, actual) in enumerate(zip(reference, measured)):
        if expected != actual:
            raise RuntimeError(f"IR mismatch on instance {i}")


def analyze(path, raw, expected, rng):
    """Flat CPU uses a reverse fixed-point scan and serial conflict builder."""
    path.mkdir(exist_ok=True)
    (path / "request").write_bytes(raw)
    env = dict(os.environ, FLAT_THREADS="1")
    cpu, _ = run([CPU, "--ir-facts"], path / "flat.facts", env, raw)
    reference, cpu_iterations = facts(cpu.stderr, False)
    timed, _ = run([CPU, "--replay"], path / "flat.log", env, raw)
    samples = list(map(float, re.findall(rb"execute_us=([0-9.]+)", timed.stderr)))
    if timed.stdout != expected or cpu.stdout != expected or len(samples) != 32:
        raise RuntimeError("Flat CPU replay mismatch")
    # Change one actual live mask while leaving the expected object untouched.
    wrong = list(reference)
    wrong[0] = (*wrong[0][:7], wrong[0][7] ^ 1, *wrong[0][8:])
    try:
        compare(reference, wrong)
    except RuntimeError as error:
        if str(error) != "IR mismatch on instance 0":
            raise
    else:
        raise RuntimeError("Bad live mask accepted")
    stats = dict(request=hashlib.sha256(raw).hexdigest(), elf=hashlib.sha256(expected).hexdigest(),
                 cpu_us=samples[1:], instances=len(reference), cpu_passes=sum(cpu_iterations),
                 max_colors=max(r[6] for r in reference),
                 live_tests=sum(r[2]*r[3] for r in reference),
                 ballots=sum(2*((r[2]+31)//32) for r in reference))
    for mode in rng.sample(IR, len(IR)):
        folder = path / mode
        folder.mkdir()
        for unit in units.MODES:
            env = dict(os.environ, GPU_IR_SCHEDULE=mode, GPU_UNIT_SCHEDULE=unit)
            result, _ = run([EVENTS, "--ir-facts"], folder / f"{unit}.facts", env, raw)
            units.verify_schedule(result.stderr, unit)
            rows, passes = facts(result.stderr, mode == "lanes")
            compare(reference, rows)
            if result.stdout != expected:
                raise RuntimeError(f"{mode}/{unit} ELF mismatch")
            if stats.setdefault("gpu_passes", passes) != passes:
                raise RuntimeError("Changed GPU liveness convergence")
        stats[mode] = units.profile(folder, raw, expected, rng, ir=mode)
    print(path.name, "instances", len(reference), "flat pipeline us", median(samples[1:]), flush=True)
    return stats


def exercise(root, stats):
    rng = random.Random(batch.SEED)
    flat = root / "flat"
    stats["flat"] = real_rust.trial(root, "flat", dict(real_rust.environment(CPU), FLAT_THREADS="1"),
                                    capture=True)
    for crate in real_rust.LEAVES:
        folder = flat / crate
        stats[crate] = analyze(root / crate, (folder / "request").read_bytes(),
                               (folder / "worker.o").read_bytes(), rng)
    for label, lengths in (("skew", units.LENGTHS), ("long", [256] * 256), ("tail", [63, 64, 65])):
        raw = units.boundaries(lengths)
        expected = subprocess.check_output([CPU], input=raw, timeout=10)
        stats[label] = analyze(root / label, raw, expected, rng)
    bad = subprocess.run([batch.FRESH], input=raw, env=dict(os.environ, GPU_IR_SCHEDULE="typo"),
                         capture_output=True, timeout=10)
    if not bad.returncode or bad.stdout or b"GPU_IR_SCHEDULE" not in bad.stderr:
        raise RuntimeError("Invalid IR schedule accepted")

    capture = root / "capture"
    capture.write_text('#!/usr/bin/env bash\nset -e -o pipefail\ntee "$RAW" | "$CPU"\n')
    capture.chmod(0o700)

    def rust(label, source):
        raw = root / f"{label}.mir"
        obj = root / f"{label}.o"
        env = dict(os.environ, RUSTC_GPU_BACKEND=str(capture), RAW=str(raw), CPU=str(CPU), FLAT_THREADS="1")
        linked.timed([batch.RUSTC, *linked.FLAGS, source, "-o", obj], env, root / f"{label}.stderr")
        stats[label] = analyze(root / label, raw.read_bytes(), obj.read_bytes(), rng)
        return obj

    for name in ("kernel", "spill", "fold"):
        rust(name, ROOT / "tools/oracle" / f"{name}.rs")
    if stats["spill"]["max_colors"] <= 10:
        raise RuntimeError("Spill pressure missing")
    names = [f"root{i:04}" for i in range(4096)]
    source = scale.fixture(root, names)
    scale.driver(root, names, os.environ)
    obj = rust("scale", source)
    scale.link(obj, os.environ)
    scale.verify(obj, names, os.environ)
    stats.update(elf=batch.digest(obj), trials=[])
    units.compare_builds(root, rng, stats, source, names, flat,
                         {m: dict(unit_schedule="block", ir_schedule=m) for m in IR})


def main():
    batch.clear_worker_settings()
    root = Path(tempfile.mkdtemp(prefix="ir-parallel-", dir=batch.RUNS))
    print(root, flush=True)
    manifest = batch.manifest()
    manifest.update(flat=batch.digest(CPU), events=batch.digest(EVENTS),
                    cargo_home=str(baseline.check_cargo_config(root)), state=baseline.snapshot())
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2))
    stats = dict(seed=batch.SEED)
    try:
        exercise(root, stats)
        stats["complete"] = True
    finally:
        (root / "results.json").write_text(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
