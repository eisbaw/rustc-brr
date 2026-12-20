"""Frozen GX10 Cargo confirmation. Each invocation gets its own run directory."""

import contextlib
import json
import os
from pathlib import Path
import random
import re
import shutil
from statistics import median
import subprocess
import sys
import tempfile
import time
import traceback

import baseline
import control
import corpus
import gpu_cargo
import inventory
from linked import batch
from compare import CPU
import trace

SERVER = batch.RUNS / "streamd"
DEVICE = dict(GPU_UNIT_SCHEDULE="block", GPU_IR_SCHEDULE="lanes")
SELECTED = "compiler"
FORK = "4b0cdece6c0aa50fce9db8c663392dd8b2d102a9"


def settings(name, mode):
    """Only the compiler graph contains the chosen function in corpus v1."""
    env = dict(RUSTC=str(control.RUSTC if mode == "stock" else batch.RUSTC))
    if mode in ("stock", "fork"):
        return env
    env["RUSTC_GPU_FRONTEND"] = "8"
    backends = dict(matched="llvm", flat=CPU, cold=batch.CLIENT, warm=batch.CLIENT)
    if name == SELECTED and mode in backends:
        env.update(RUSTC_GPU_RLIB=gpu_cargo.LEAF, RUSTC_GPU_BACKEND=str(backends[mode]))
        if mode == "flat":
            env["FLAT_THREADS"] = "1"
    return env


def check_role(name, mode, env):
    role = "control" if mode == "stock" else "candidate"
    inventory.check_role(role, env["RUSTC"])
    switches = {k:v for k,v in env.items() if k.startswith("RUSTC_GPU_") or k in ("RUSTC", "FLAT_THREADS")}
    if switches != settings(name, mode):
        raise ValueError(f"{name} {mode} settings differ: {switches}")


def check_calls(rows, expected):
    if (len(rows) != expected or len({r[0] for r in rows}) != expected or
            any(len(r) != 11 or r[1:3] != [0, 1] or r[9] != 1 for r in rows)):
        raise ValueError(f"Expected {expected} stream replies, got {rows}")


def wait_until(process, predicate):
    until = time.monotonic() + 10
    while not predicate():
        if process.poll() is not None or time.monotonic() >= until:
            raise RuntimeError("Failed to start streamd")
        time.sleep(.0005)


@contextlib.contextmanager
def worker(record, version, stats, expected, *, warm=False):
    """For cold starts CUDA initializes concurrently. Include teardown and all waiting."""
    log, err = record / "stream.log", record / "stream.stderr"
    with tempfile.TemporaryDirectory() as tmp, log.open("x") as out, err.open("x") as errors:
        sock = str(Path(tmp) / "stream.sock")
        env = dict(os.environ, GPU_BATCH_SOCKET=sock, **DEVICE)
        start = time.monotonic_ns()
        server = subprocess.Popen([SERVER, "1", "live"], env=env, stdout=out, stderr=errors)
        try:
            wait_until(server, lambda: "listening pid=" in err.read_text())
            if warm:
                wait_until(server, lambda: log.read_text().endswith("\n"))
            stats["start_ns"] = time.monotonic_ns() - start
            yield sock
        finally:
            server.terminate()
            _, status, usage = os.wait4(server.pid, 0)
            stats["lifetime_ns"] = time.monotonic_ns() - start
            stats["maxrss_kib"] = usage.ru_maxrss
            server.returncode = os.waitstatus_to_exitcode(status)
            if server.returncode:
                raise RuntimeError(f"Failed stream worker: {err}")
    first, *rows = log.read_text().splitlines()
    ready, init, reserved, actual = first.split()
    markers = err.read_text().splitlines()
    if (ready != "ready" or actual != version or
            not {"GPU unit=block", "GPU ir=lanes"}.issubset(markers)):
        raise ValueError(f"Worker identity or schedule changed: {first} {markers}")
    calls = [list(map(int, row.split())) for row in rows]
    check_calls(calls, expected)
    stats.update(init_us=int(init), device_bytes=int(reserved), version=actual, calls=calls,
                 pinned_bytes=int(re.search(r"pinned_bytes=(\d+)", err.read_text())[1]), **DEVICE)


def orders(rng, modes):
    yield list(modes)  # excluded warmup
    rounds = []
    for _ in range(baseline.REPETITIONS // 2):
        order = rng.sample(modes, len(modes))
        rounds += [order, order[::-1]]
    rng.shuffle(rounds)
    yield from rounds


def native(binary, args, expected):
    corpus.check_output(binary, args, expected)
    runs = []
    for _ in range(11):
        start = time.monotonic_ns()
        corpus.check_output(binary, args, expected)
        runs.append(time.monotonic_ns() - start)
    sections = control.output("size", "-A", binary).splitlines()
    text, = [int(l.split()[1]) for l in sections if l.startswith(".text ")]
    return dict(binary_bytes=binary.stat().st_size, text_bytes=text,
                runtime_ns=median(runs), executions_ns=runs)


def archive(record, units, mode, binary, ref):
    unit, = [u for u in units if u["target"]["name"] == "rustc_lexer"]
    rlib, = [Path(f) for f in unit["filenames"] if f.endswith(".rlib")]
    if mode in ("capture", "flat", "cold", "warm"):
        member = gpu_cargo.archive(record, rlib, mixed=True, capture_dir=ref)
        if member["symbol"] not in control.output("nm", binary):
            raise ValueError("Selected GPU function missing in executable")
        return member
    if "resident_gpu" in control.output("ar", "t", rlib):
        raise ValueError(f"GPU object in {mode}")
    if mode == "matched" and "is_whitespace" not in control.output("nm", binary):
        raise ValueError("No matching LLVM definition")


def release(record, name, args, expected, mode, version, ref, socket):
    with tempfile.TemporaryDirectory(dir=record) as tmp:
        work = shutil.copytree(corpus.SUITE, Path(tmp) / "workspace")
        target = Path(tmp) / "target"
        binary = target / "release" / name
        env = dict(corpus.build_env(target), **settings(name, mode))
        check_role(name, mode, env)
        if mode == "capture":
            env.update(RUSTC_GPU_RLIB=gpu_cargo.LEAF, RUSTC_GPU_BACKEND=str(gpu_cargo.capture(ref)))
        command = corpus.build_command(name, "release")
        stream = {}
        cold = name == SELECTED and mode == "cold"
        scope = worker(record, version, stream, 1) if cold else contextlib.nullcontext(socket)
        with scope as sock:
            if mode in ("warm", "cold") and name == SELECTED:
                env["GPU_BATCH_SOCKET"] = sock
            start = time.monotonic_ns()
            row = baseline.invoke(command, work, env, record / "cargo")
            row.update(start_ns=start, end_ns=time.monotonic_ns())
        if cold:
            row.update(cargo_ns=row["wall_ns"], wall_ns=stream["lifetime_ns"], stream=stream)
        row.update(native(binary, args, expected))
        units = [m for m in map(json.loads, (record / "cargo.jsonl").read_text().splitlines())
                 if m["reason"] == "compiler-artifact"]
        names = [u["target"]["name"] for u in units]
        selected = name == SELECTED
        if (name not in names or ("rustc_lexer" in names) != selected or any(u["fresh"] for u in units)
                or "jobserver" in (record / "cargo.stderr").read_text()):
            raise ValueError(f"Wrong graph, host policy or cache hit in {record}")
        if selected:
            row["member"] = archive(record, units, mode, binary, ref)
        return dict(row, units=sorted(names), gpu_calls=int(selected and mode in ("cold","warm")),
                    settings=settings(name, mode))


def developer(record, name, args, expected, mode, scenario, i):
    env = settings(name, mode)
    check_role(name, mode, env)
    saved = os.environ.copy()
    try:
        os.environ.update(env)
        result = baseline.trial(record, name, args, expected, scenario, i)
        return dict(result, settings=env)
    finally:
        os.environ.clear()
        os.environ.update(saved)


def collect(root, manifest, phase):
    rng = random.Random(batch.SEED)
    cases = corpus.cases()
    version = manifest["worker_sources_sha256"]
    ref = root / "reference"
    if phase in ("release", "warm"):
        ref.mkdir()
        release(ref, SELECTED, *cases[SELECTED], "capture", version, ref, None)
    if phase == "developer":
        # A dev build requests debug info and is explicitly rejected by the rlib driver.
        ref.mkdir()
        with tempfile.TemporaryDirectory(dir=ref) as target:
            # Request structured errors for this untimed rejection check. Cargo
            # renders them on stderr for the frozen timing command by default.
            diagnostic = corpus.build_command(SELECTED, "dev")
            diagnostic[-1] = "--message-format=json"
            gpu_cargo.run(diagnostic,
                          dict(corpus.build_env(target), **settings(SELECTED, "cold")),
                          corpus.SUITE, ref, reject="no overflow checks, debug info")
    service = {}
    scope = (worker(root, version, service, 11, warm=True) if phase == "warm"
             else contextlib.nullcontext(None))
    with scope as sock, (root / "samples.jsonl").open("x", buffering=1) as log:
        for name, (args, expected) in cases.items():
            selected = name == SELECTED
            if (phase == "warm" and not selected) or (phase == "developer" and selected):
                continue
            scenarios = baseline.SCENARIOS[1:] if phase == "developer" else ("release",)
            for scenario in scenarios:
                if scenario != "release":
                    modes = ["stock", "cold"]
                elif phase == "warm":
                    modes = ["stock", "warm"]
                else:
                    modes = ["stock", "fork", "cold"]
                    if selected:
                        modes += ["frontend", "matched", "flat"]
                values = {mode: [] for mode in modes}
                units = None
                for i, sequence in enumerate(orders(rng, modes)):
                    for mode in sequence:
                        record = root / f"{name}-{scenario}-{i}-{mode}"
                        record.mkdir()
                        row = dict(name=name, scenario=scenario, iteration=i, mode=mode)
                        try:
                            if scenario == "release":
                                row.update(release(record, name, args, expected, mode, version, ref, sock))
                                if units is not None and row["units"] != units:
                                    raise ValueError(f"Graph changed in {record}")
                                units = row["units"]
                            else:
                                row.update(developer(record, name, args, expected, mode, scenario, i))
                            if i:
                                values[mode].append(row["wall_ns"]/1e6)
                        except (Exception, SystemExit):
                            row["failure"] = traceback.format_exc()
                            raise
                        finally:
                            print(json.dumps(row), file=log)
                print(name, scenario, {m:round(median(v), 2) for m,v in values.items()}, flush=True)
    (root / "service.json").write_text(json.dumps(service))


def profile(root, manifest):
    env = dict(settings(SELECTED, "cold"), RUSTC_GPU_PREP_TRACE="1")
    service = {}
    target = root / "trace"
    # Profiled Cargo timings use an already-initialized daemon. Only one graph calls it.
    with worker(root, manifest["worker_sources_sha256"], service, 1, warm=True) as sock:
        os.environ.update(env, GPU_BATCH_SOCKET=sock)
        trace.trace(target, candidate=True, modes=("default",))
    rows = {}
    for name in corpus.cases():
        path = target / name / "default"
        row = inventory.validate_profile(path, "candidate")
        prep = [l.split() for l in (path / "cargo.stderr").read_text().splitlines()
                if l.startswith("GPU_PREP ")]
        packs = [r for r in prep if r[2] == "pack"]
        if (not prep or any(r[4:6] != ["8", "false"] for r in prep)
                or len(packs) != int(name == SELECTED)):
            raise ValueError(f"Missing or wrong schedule for {name}: {prep}")
        rows[name] = dict(row, prep=prep, trace_sha256=control.tree_digest(path, ["."]))
    (root / "profiles.json").write_text(json.dumps(dict(packages=rows, service=service)))


def main(phase):
    batch.clear_worker_settings()
    for key in list(os.environ):
        if key.startswith(("GPU_", "RUSTC_", "CARGO_PROFILE_", "CARGO_BUILD_", "CARGO_TARGET_")):
            del os.environ[key]
    root = Path(tempfile.mkdtemp(prefix=f"confirmation-{phase}-", dir=batch.RUNS))
    print(root, flush=True)
    identity = batch.manifest()
    if identity["fork"]["revision"] != FORK:
        raise ValueError("Unexpected fork revision")
    identity.pop("cases")
    identity.pop("modes")
    identity.update(phase=phase, server=batch.digest(SERVER), flat=batch.digest(CPU),
                    cargo_home=str(baseline.check_cargo_config(root)), before=baseline.snapshot())
    (root / "manifest.json").write_text(json.dumps(identity, indent=2))
    if phase == "profile":
        profile(root, identity)
    elif phase in ("release", "warm", "developer"):
        collect(root, identity, phase)
    else:
        raise ValueError(phase)
    (root / "finished.json").write_text(json.dumps(baseline.snapshot()))


if __name__ == "__main__":
    main(sys.argv[1])
