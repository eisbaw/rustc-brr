"""Measure CUDA scheduling on exact Rust requests and synthetic GPU5 boundaries."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os
from pathlib import Path
import random
import re
from statistics import median
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import baseline
import linked
import real_rust
from compare import CPU, EVENTS, batch, run
import scale

MODES = ("block", "warp")
LENGTHS = [31, 32, 33, 63, 64, 65, 256] + 124 * [6]


def boundaries(lengths):
    """GPU5 max scratch and lane tails. Branch from PC 1 to count-2."""
    def ins(op, dst=0, left=0, literal=0, no=0, yes=0):
        return [op, dst, no, yes, 0, 0, 0, left, 0, 1, literal, 0, 0, 0, 0]

    words = [0x35555047, 0, len(lengths), len(lengths), 0] + [0] * (9 * len(lengths))
    for i, count in enumerate(lengths):
        name = len(words)
        words.extend(struct.unpack("<3I", f"root{i:04}".encode() + bytes(4)))
        types = len(words)
        words.extend([1, 1, 1, 2])  # result, x, n, x < n
        starts = len(words)
        words.extend([0, 2, count - 2])
        head = 5 + 9 * i
        words[head:head+9] = [name, 2, 0, 4, types, 3, starts, len(words), count]
        words.extend([4, 3, 0, 0, 0, 0, 0, 1, 0, 0, 2, 0, 0, 0, 0])  # Lt
        words.extend(ins(11, left=3, no=1, yes=2))
        words.extend(ins(1, 2, 2) * (count - 6))
        words.extend(ins(3, 0, 2, 2) + ins(13))  # n-2
        words.extend(ins(2, 0, 1, 3) + ins(13))  # x+3
    words[1] = len(words)
    return struct.pack(f"<{len(words)}I", *words)


def verify_schedule(stderr, mode):
    if re.findall(rb"^GPU unit=(.*)$", stderr, re.M) != [mode.encode()]:
        raise RuntimeError(f"Missing or wrong {mode} schedule")


def profile(directory, raw, expected, rng, ir=None):
    """Time device-only execution. Exclude first repetition from each series."""
    env = os.environ.copy()
    if ir is not None:
        env["GPU_IR_SCHEDULE"] = ir
    rows = {}
    for mode in rng.sample(MODES, len(MODES)):
        row = rows[mode] = {}
        for arg in ("--replay", "--unit-profile"):
            result, _ = run([EVENTS, arg], directory / (mode + arg),
                            dict(env, GPU_UNIT_SCHEDULE=mode), raw)
            verify_schedule(result.stderr, mode)
            if ir is not None and f"GPU ir={ir}".encode() not in result.stderr.splitlines():
                raise RuntimeError(f"Missing IR schedule {ir}")
            if result.stdout != expected:
                raise RuntimeError(f"{directory} {mode} {arg} ELF mismatch")
            values = list(map(float, re.findall(rb"execute_us=([0-9.]+)", result.stderr)))
            if len(values) != 32:
                raise RuntimeError("Missing CUDA event timings")
            row["pipeline_us" if arg == "--replay" else "instances_us"] = values[1:]
        lines = result.stderr.decode().splitlines()
        row["kernels"] = [line for line in lines if line.startswith("kernel=")]
        row["sizes"] = {int(k): int(v) for k, v in re.findall(rb"ops=(\d+) count=(\d+)", result.stderr)}
        row["capacity"], ops, row["scratch"] = map(int, re.search(
            rb"capacity=(\d+) stride_ops=(\d+) scratch=(\d+)", result.stderr).groups())
        kernels = ["block"] if mode == "block" else ["warp"] + ["block"] * (ops > 64)
        if ([k.split()[0].split("=")[1] for k in row["kernels"]] != kernels
                or not row["sizes"] or row["scratch"] != row["capacity"] * 4 * (16 + 27 * ops)):
            raise RuntimeError(f"Unexpected launch geometry or scratch for {directory}")
        print(directory.name, mode, "pipeline/instances us", median(row["pipeline_us"]),
              median(row["instances_us"]), row["sizes"], flush=True)
    if rows["warp"]["sizes"] != rows["block"]["sizes"]:
        raise RuntimeError("Different specialized graphs")
    return rows


def synthetic(root, rng, stats):
    """Check all exports in both permutations with flat and fresh GPU workers."""
    pairs = []
    for label, lengths in (("skew", LENGTHS), ("reverse", LENGTHS[::-1])):
        path = root / label
        path.mkdir()
        names = [f"root{i:04}" for i in range(len(lengths))]
        scale.driver(path, names, os.environ)
        raw = boundaries(lengths)
        (path / "request").write_bytes(raw)
        flat, _ = run([CPU], path / "flat.log", dict(os.environ, FLAT_THREADS="1"), raw)
        for mode in MODES:
            env = dict(os.environ, GPU_UNIT_SCHEDULE=mode)
            result, _ = run([batch.FRESH], path / f"{mode}.log", env, raw)
            verify_schedule(result.stderr, mode)
            if result.stdout != flat.stdout:
                raise RuntimeError(f"{path} {mode} differs from flat")
            obj = path / f"{mode}.o"
            obj.write_bytes(result.stdout)
            scale.link(obj, env)
            scale.verify(obj, names, env)
        stats[label] = profile(path, raw, flat.stdout, rng)
        if stats[label]["warp"]["sizes"] != {n: lengths.count(n) for n in lengths}:
            raise RuntimeError("Tail coverage missing")
        pairs.append((raw, flat.stdout))
    bad = subprocess.run([batch.FRESH], env=dict(os.environ, GPU_UNIT_SCHEDULE="typo"),
                         input=raw, capture_output=True, timeout=10)
    if not bad.returncode or bad.stdout or b"GPU_UNIT_SCHEDULE" not in bad.stderr:
        raise RuntimeError("Unknown schedule accepted")
    return pairs


def mixed_slots(root, pairs, stats):
    """Exercise different counts and capacities at each y slot."""
    with batch.worker(root, "mixed", len(pairs), 100000, stats, unit_schedule="warp") as env:
        def check(pair):
            raw, expected = pair
            if subprocess.check_output([batch.CLIENT], input=raw, env=env, timeout=10) != expected:
                raise RuntimeError("Wrong result in unequal batch")
        with ThreadPoolExecutor(max_workers=len(pairs)) as pool:
            for sequence in (pairs, pairs[::-1]):
                list(pool.map(check, sequence))
    logs = (root / "mixed.log").read_text().splitlines()[1:]
    if len(logs) != 2 * len(pairs) or any(int(row.split()[2]) != len(pairs) for row in logs):
        raise RuntimeError("Unequal inputs did not share the same grid")


def exercise(root, rng, stats):
    reference = root / "flat"
    stats["flat"] = real_rust.trial(root, "flat", dict(real_rust.environment(CPU), FLAT_THREADS="1"),
                                    capture=True)
    pairs = synthetic(root, rng, stats)
    for crate in real_rust.LEAVES:
        folder = reference / crate
        raw = (folder / "request").read_bytes()
        elf = (folder / "worker.o").read_bytes()
        stats[crate] = profile(folder, raw, elf, rng)
        pairs.append((raw, elf))
    mixed_slots(root, pairs, stats)

    names = [f"root{i:04}" for i in range(4096)]
    source = scale.fixture(root, names)
    scale.driver(root, names, os.environ)
    raw = root / "scale.mir"
    obj = root / "scale.o"
    capture = root / "capture"
    capture.write_text('#!/usr/bin/env bash\nset -e -o pipefail\ntee "$RAW" | "$CPU"\n')
    capture.chmod(0o700)
    env = dict(os.environ, RUSTC_GPU_BACKEND=str(capture), RAW=str(raw), CPU=str(CPU), FLAT_THREADS="1")
    linked.timed([batch.RUSTC, *linked.FLAGS, source, "-o", obj], env, root / "scale.stderr")
    scale.link(obj, env)
    scale.verify(obj, names, env)
    stats["scale"] = profile(root, raw.read_bytes(), obj.read_bytes(), rng)
    stats.update(request=batch.digest(raw), elf=batch.digest(obj), trials=[])

    compare_builds(root, rng, stats, source, names, reference,
                   {m: dict(unit_schedule=m) for m in MODES})


def compare_builds(root, rng, stats, source, names, reference, settings):
    modes = tuple(settings)
    if len(modes) != 2:
        raise ValueError("Expected two schedules")
    # Equal lifetime for both services. Only the server under test receives work.
    with ExitStack() as stack:
        services = {m: stack.enter_context(batch.worker(root, m, 1, 0, stats, **settings[m]))
                    for m in modes}
        order = [modes, modes[::-1]] * 5
        rng.shuffle(order)
        for i, pair in enumerate([modes, *order]):
            for mode in pair:
                label = f"{i}-{mode}"
                service = services[mode]
                target = root / (label + ".o")
                row = linked.timed([batch.RUSTC, *linked.FLAGS, source, "-o", target],
                                   dict(service, RUSTC_GPU_BACKEND=str(batch.CLIENT)),
                                   root / (label + ".stderr"))
                if batch.digest(target) != stats["elf"]:
                    raise RuntimeError(f"Scale ELF mismatch {target}")
                row.update(link_ms=scale.link(target, service), mode=mode, trial=i)
                scale.verify(target, names, service)
                overrides = dict(real_rust.environment(batch.CLIENT),
                                 GPU_BATCH_SOCKET=service["GPU_BATCH_SOCKET"])
                cargo = real_rust.trial(root, label, overrides, reference)
                row["cargo_ms"] = cargo["wall_ns"] / 1e6
                stats["trials"].append(row)
                print(label, row["wall_ms"], row["link_ms"], row["cargo_ms"], flush=True)
    for mode in modes:
        jobs = (root / f"{mode}.log").read_text().splitlines()[1:]
        if len(jobs) != 33 or any(j.split()[-1] != "1" for j in jobs):
            raise RuntimeError(f"Incomplete dispatches {mode}")


def main():
    batch.clear_worker_settings()
    root = Path(tempfile.mkdtemp(prefix="unit-parallel-", dir=batch.RUNS))
    print(root, flush=True)
    manifest = batch.manifest()
    manifest.update(flat=batch.digest(CPU), events=batch.digest(EVENTS),
                    cargo_home=str(baseline.check_cargo_config(root)), state=baseline.snapshot())
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2))
    stats = dict(seed=batch.SEED)
    try:
        exercise(root, random.Random(batch.SEED), stats)
        stats["complete"] = True
    finally:
        (root / "results.json").write_text(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
