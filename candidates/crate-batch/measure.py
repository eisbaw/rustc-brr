"""Measure real rustc object builds. Stages model a barrier between dependency waves."""
import concurrent.futures
import contextlib
import hashlib
import itertools
import json
import os
from pathlib import Path
import random
import socket
import statistics
import struct
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import control
import oracle

RUNS = ROOT / "runs"
RUSTC = control.CANDIDATE_RUSTC
CLIENT = RUNS / "batch-client"
SERVICE = RUNS / "batchd"
FRESH = RUNS / "worker"
CASES = {"single": [1], "parallel": [4], "gated": [1, 3, 1]}
MODES = {"single": (1, 0), "batch": (4, 500)}
SEED = 520023


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clear_worker_settings():
    """Keep shell overrides out of named benchmark modes and their controls."""
    for key in ("RUSTC_GPU_SOURCE", "RUSTC_GPU_REQUIRE_SOURCE",
                "RUSTC_GPU_BACKEND", "RUSTC_GPU_RLIB", "RUSTC_GPU_WHOLE", "RUSTC_GPU_OPTIMIZE",
                "RUSTC_GPU_WIDE", "RUSTC_GPU_INSTANCES", "RUSTC_GPU_HIR", "RUSTC_GPU_MEMORY", "RUSTC_GPU_TYPED", "GPU_TYPED_NO_OPT",
                "GPU_CLEANUP", "GPU_UNIT_SCHEDULE", "GPU_IR_SCHEDULE",
                "GPU_BATCH_SOCKET", "GPU_BATCH_ORIGINAL_SELECTOR", "FLAT_THREADS",
                "RUSTC_GPU_FRONTEND", "RUSTC_GPU_LARGE_CRATES", "RUSTC_GPU_RANK",
                "RUSTC_GPU_PREP_TRACE", "RUSTC_GPU_PACK"):
        os.environ.pop(key, None)


def manifest():
    env = control.preflight()
    candidate = control.verified_candidate(RUSTC, env["fork"])
    env.update(candidate=candidate, fresh=control.verified_worker(), seed=SEED,
               service=digest(SERVICE), client=digest(CLIENT), modes=MODES, cases=CASES,
               sources=control.tree_digest(Path(__file__).parent, ["."]))
    return env


@contextlib.contextmanager
def worker(path, name, slots, delay, stats, *, unit_schedule=None, ir_schedule=None):
    with tempfile.TemporaryDirectory() as temp:
        target = Path(temp) / "batch.sock"
        env = dict(os.environ, GPU_BATCH_SOCKET=str(target))
        if unit_schedule is not None:
            env["GPU_UNIT_SCHEDULE"] = unit_schedule
        if ir_schedule is not None:
            env["GPU_IR_SCHEDULE"] = ir_schedule
        stderr = path / f"{name}.stderr"
        capture = stderr.open("x") if unit_schedule is not None or ir_schedule is not None else contextlib.nullcontext()
        start = time.monotonic_ns()
        with capture as errors, (path / f"{name}.log").open("x") as log:
            server = subprocess.Popen([SERVICE, str(slots), str(delay)], env=env, stdout=log, stderr=errors)
            try:
                while not log.tell() and time.monotonic_ns() - start < 10**10:
                    if server.poll() is not None:
                        raise RuntimeError(f"server failed: {server.returncode}")
                    time.sleep(.001)
                startup = (time.monotonic_ns() - start) / 1e6
                ready, micros, allocated, version = (path / f"{name}.log").read_text().splitlines()[0].split()
                version_now = control.output("bash", "candidates/crate-batch/build.sh", "--version")
                if ready != "ready" or version != version_now:
                    raise RuntimeError("service stale or unavailable, rebuild with just batch")
                stats[name] = dict(startup_ms=startup, init_us=int(micros),
                                   gpu_buffer_bytes=int(allocated), version=version)
                if unit_schedule is not None:
                    if f"GPU unit={unit_schedule}" not in stderr.read_text().splitlines():
                        raise RuntimeError(f"Missing service schedule in {stderr}")
                    stats[name]["unit_schedule"] = unit_schedule
                if ir_schedule is not None:
                    if f"GPU ir={ir_schedule}" not in stderr.read_text().splitlines():
                        raise RuntimeError(f"Missing IR schedule in {stderr}")
                    stats[name]["ir_schedule"] = ir_schedule
                yield env
                status = Path(f"/proc/{server.pid}/status").read_text().splitlines()
                stats[name]["peak_host_kib"] = int(next(s for s in status if s.startswith("VmHWM:")).split()[1])
            finally:
                server.terminate()
                if server.wait(10) != 0:
                    raise RuntimeError(f"service failed: {server.returncode}")


def compile_one(path, label, index, mode, env, reference=None):
    obj = path / f"{label}-{index}.o"
    command = [RUSTC, *oracle.FLAGS, "-Cpanic=abort", "--crate-name", f"kernel{index % 2}",
               path / f"k{index}.rs", "-o", obj]
    backend = FRESH if mode == "fresh" else CLIENT
    start = time.monotonic_ns()
    run = subprocess.run(command, env=dict(env, RUSTC_GPU_BACKEND=str(backend)),
                         capture_output=True, timeout=30)
    end = time.monotonic_ns()
    obj.with_suffix(".stderr").write_bytes(run.stderr)
    run.check_returncode()
    sha = digest(obj)
    if reference and reference[index] != sha:
        raise RuntimeError(f"wrong response {obj}: expected {reference[index]}, got {sha}")
    return dict(start_ns=start, end_ns=end, index=index, sha256=sha)


def validate(path, stats):
    """Use a real worker request for cancellation and revision checks."""
    with worker(path, "check", 4, 5000, stats) as env:
        subprocess.run(["just", "oracle", "--worker", CLIENT], env=env, cwd=ROOT, check=True)
        capture = path / "capture"
        capture.write_text('#!/bin/sh\ntee "$REQUEST" | "$CLIENT"\n')
        capture.chmod(0o700)
        obj = path / "check.o"
        req = path / "input.mir"
        subprocess.run([RUSTC, *oracle.FLAGS, "-Cpanic=abort", path / "k0.rs", "-o", obj],
                       env=dict(env, REQUEST=str(req), CLIENT=str(CLIENT), RUSTC_GPU_BACKEND=str(capture)),
                       check=True)
        data = req.read_bytes()
        header = struct.pack("<65s3xIQ", stats["check"]["version"].encode(), len(data), 77)
        target = env["GPU_BATCH_SOCKET"]
        with socket.socket(socket.AF_UNIX) as stale:
            stale.settimeout(3)
            stale.connect(target)
            stale.sendall(bytes(65) + header[65:] + data)
            try:
                if stale.recv(1):
                    raise RuntimeError("stale worker revision accepted")
            except ConnectionResetError:
                pass
        with socket.socket(socket.AF_UNIX) as cancelled:
            cancelled.connect(target)
            cancelled.sendall(header + data)
        run = subprocess.run([CLIENT], input=data, capture_output=True, env=env, check=True)
        if run.stdout != obj.read_bytes():
            raise RuntimeError("lost reply after cancellation")
    # Stopping the service must fail closed, then a new process must serve fresh inputs.
    missing = subprocess.run([CLIENT], input=data, capture_output=True, env=env)
    if missing.returncode == 0 or missing.stdout:
        raise RuntimeError("client accepted a stopped service")
    events = (path / "check.log").read_text().splitlines()[1:]
    if not any(row.startswith("77 ") and row.endswith(" 0") for row in events):
        raise RuntimeError("did not observe cancelled reply")


def measure(path):
    clear_worker_settings()
    print(path, flush=True)
    metadata = manifest()
    (path / "manifest.json").write_text(json.dumps(metadata, indent=2))
    kernel = (ROOT / "tools/oracle/kernel.rs").read_text()
    for i in range(5):
        (path / f"k{i}.rs").write_text(kernel.replace("x + 3", f"x + {i+3}"))
    stats = {}
    validate(path, stats)
    reference = [compile_one(path, "ref", i, "fresh", os.environ)["sha256"] for i in range(5)]
    if len(set(reference)) != len(reference):
        raise RuntimeError("distinct constants generated identical objects")
    rows = []
    rng = random.Random(SEED)
    with contextlib.ExitStack() as stack:
        services = {name: stack.enter_context(worker(path, name, *config, stats))
                    for name, config in MODES.items()}
        services["fresh"] = os.environ
        pool = stack.enter_context(concurrent.futures.ThreadPoolExecutor(4))
        out = stack.enter_context((path / "rows.jsonl").open("x", buffering=1))
        for case, widths in CASES.items():
            # 12 trials, each permutation twice. Pair by iteration within each case.
            orders = list(itertools.permutations(services)) * 2
            rng.shuffle(orders)
            for i, order in enumerate([tuple(services)] + orders):
                for mode in order:
                    label = f"{case}-{i}-{mode}"
                    jobs = []
                    start = time.monotonic_ns()
                    for width in widths:
                        futures = [pool.submit(compile_one, path, label, j, mode, services[mode], reference)
                                   for j in range(len(jobs), len(jobs) + width)]
                        jobs.extend(f.result() for f in futures)
                    end = max(j["end_ns"] for j in jobs)
                    row = dict(case=case, iteration=i, mode=mode, start_ns=start, jobs=jobs,
                               wall_ms=(end-start)/1e6)
                    print(json.dumps(row), file=out)
                    if i:
                        rows.append(row)
                print(case, i, flush=True)
    for name in MODES:
        events = [list(map(int, line.split())) for line in
                  (path / f"{name}.log").read_text().splitlines()[1:]]
        expected = 13 * sum(sum(v) for v in CASES.values())
        if len(events) != expected or any(e[-1] != 1 for e in events):
            raise RuntimeError("missing or failed service replies")
        stats[name].update(max_width=max(e[2] for e in events),
                           batched=sum(e[2] > 1 for e in events),
                           queue_us=statistics.median(e[4]-e[3] for e in events),
                           launches_us=statistics.median(e[6]-e[5] for e in events))
    if stats["batch"]["max_width"] == 1:
        raise RuntimeError("no concurrent dispatches observed")
    for case in CASES:
        by_mode = {}
        for mode in services:
            trials = [r for r in rows if r["case"] == case and r["mode"] == mode]
            times = [r["wall_ms"] for r in trials]
            latency = [(j["end_ns"] - j["start_ns"])/1e6 for r in trials for j in r["jobs"]]
            by_mode[mode] = times
            stats[f"{case}/{mode}"] = dict(median_ms=statistics.median(times),
                request_p95_ms=statistics.quantiles(latency, n=20, method="inclusive")[18],
                crates_per_s=1000 * len(latency)/sum(times))
        gain = [1-b/s for s,b in zip(by_mode["single"], by_mode["batch"])]
        bootstrap = sorted(statistics.median(rng.choices(gain, k=len(gain))) for _ in range(10000))
        stats[f"{case}/paired"] = dict(batching_reduction=statistics.median(gain),
                                       ci95=[bootstrap[249],bootstrap[9749]])
    (path / "summary.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    measure(Path(tempfile.mkdtemp(prefix="batch-", dir=RUNS)))
