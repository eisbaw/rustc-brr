"""GX10 stream measurements. Keep traced replays separate from clean Cargo timings."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import random
import re
import signal
import socket
from statistics import median
import struct
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from activity import device_trace, overlap_us
import baseline
import corpus
import linked
import real_rust
from compare import CPU, batch
import scale

STREAM = batch.RUNS / "streamd"
HEADER = struct.Struct("<65s3xIQ")
LIBS = [f"leaf{i}" for i in range(4)]
SELECT = ",".join(f"{lib}::compute" for lib in LIBS)


def events(path, name):
    lines = (path / f"{name}.log").read_text().splitlines()
    rows = [list(map(int, line.split())) for line in lines if line and line[0].isdigit()]
    if len(set(r[0] for r in rows)) != len(rows) or any(r[9] != 1 for r in rows):
        raise ValueError(f"Repeated nonce or failed request in {name}")
    return rows


@contextmanager
def worker(path, name, slots, stats, mode="live", trace=False):
    """Profile a single service process. Never include the trace in latency trials."""
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GPU_BATCH_SOCKET=f"{tmp}/stream.sock", GPU_UNIT_SCHEDULE="block",
                   GPU_IR_SCHEDULE="lanes")
        cmd = [STREAM, str(slots), mode]
        if trace:
            cmd = ["nsys", "profile", "--trace=cuda", "--sample=none", "--cpuctxsw=none",
                   "--export=sqlite", "-o", path / name, *cmd]
        log, err = path / f"{name}.log", path / f"{name}.stderr"
        with log.open("x") as output, err.open("x") as errors:
            start = time.monotonic_ns()
            server = subprocess.Popen(cmd, stdout=output, stderr=errors, env=env)
            pid = None
            try:
                while True:
                    ready = re.search(r"^ready (\d+) (\d+) (\w+)$", log.read_text(), re.M)
                    if ready:
                        break
                    if server.poll() is not None or time.monotonic_ns()-start > 30*10**9:
                        raise RuntimeError(f"No stream server ready in {log} or {err}")
                    time.sleep(.001)
                startup = (time.monotonic_ns() - start) / 1e6
                messages = err.read_text()
                match = re.search(rf"listening pid=(\d+) slots={slots} mode={mode} pinned_bytes=(\d+)", messages)
                if not match or "GPU unit=block" not in messages or "GPU ir=lanes" not in messages:
                    raise RuntimeError(f"Wrong stream configuration in {err}")
                pid = int(match[1])
                current = batch.control.output("bash", "candidates/crate-batch/build.sh", "--version")
                if current != ready[3]:
                    raise RuntimeError("Stale stream server, run just batch")
                stats[name] = dict(startup_ms=startup, init_us=int(ready[1]), version=current,
                                   gpu_buffer_bytes=int(ready[2]), pinned_bytes=int(match[2]))
                yield env
                status = Path(f"/proc/{pid}/status").read_text()
                stats[name]["peak_host_kib"] = int(re.search(r"VmHWM:\s+(\d+)", status)[1])
            finally:
                if server.poll() is None:
                    if pid and trace:
                        os.kill(pid, signal.SIGTERM)
                    else:
                        server.terminate()
                if server.wait(60):
                    raise RuntimeError(f"Stream server failed, see {err}")


def connect(env):
    sock = socket.socket(socket.AF_UNIX)
    sock.settimeout(8)
    sock.connect(env["GPU_BATCH_SOCKET"])
    return sock


def receive(sock, n):
    data = sock.recv(n, socket.MSG_WAITALL)
    while len(data) < n:
        rest = sock.recv(n-len(data))
        if not rest:
            raise RuntimeError("Premature disconnect")
        data += rest
    return data


def check_reply(sock, version, nonce, expected):
    packet = receive(sock, HEADER.size)
    if packet != HEADER.pack(version, len(expected), nonce) or receive(sock, len(expected)) != expected:
        raise RuntimeError(f"Wrong stream response for {nonce}")


def submit(env, version, nonce, pair):
    raw, expected = pair
    with connect(env) as sock:
        sock.sendall(HEADER.pack(version, len(raw), nonce) + raw)
        check_reply(sock, version, nonce, expected)


def exercise_errors(path, stats, pairs):
    with worker(path, "errors", 2, stats) as env:
        version = stats["errors"]["version"].encode()
        raw, expected = pairs[0]
        with connect(env) as slow:
            slow.sendall(HEADER.pack(version, len(raw), 1))
            submit(env, version, 2, pairs[1])
            slow.sendall(raw)
            check_reply(slow, version, 1, expected)
        for tag, payload in [(version, bytes(32)), (b"stale", raw)]:
            with connect(env) as bad:
                bad.sendall(HEADER.pack(tag, len(payload), 3) + payload)
                try:
                    if bad.recv(80):
                        raise RuntimeError("Malformed input returned data")
                except ConnectionResetError:
                    pass
        with connect(env) as closed:
            closed.sendall(HEADER.pack(version, len(raw), 4) + raw)
        submit(env, version, 5, pairs[1])
        submit(env, version, 6, pairs[0])
    rows = [line.split() for line in (path / "errors.log").read_text().splitlines()[1:]]
    if [r[0] for r in rows[:2]] != ["2", "1"] or not any(r[0] == "4" and r[9] == "0" for r in rows):
        raise RuntimeError("Missing out-of-order reply or disconnect test")
    # An unavailable service must propagate failure through the actual worker.
    run = subprocess.run([batch.CLIENT], input=raw, env=env, capture_output=True, timeout=5)
    if not run.returncode or run.stdout:
        raise RuntimeError("Unexpected fallback")


def captured(path):
    """Rust compiler emits two requests with identical symbols but different instructions."""
    names = [f"root{i:04}" for i in range(32)]
    pairs = []
    for index in range(2):
        folder = path / f"capture{index}"
        folder.mkdir()
        source = scale.fixture(folder, names, mutate=names[0] if index else None)
        env = dict(os.environ, RUSTC_GPU_BACKEND=str(real_rust.SOURCE / "capture.py"),
                   CAPTURE_DIR=str(path), CAPTURE_WORKER=str(CPU), FLAT_THREADS="1",
                   CARGO_CRATE_NAME=f"captured{index}")
        obj = folder / "out.o"
        linked.timed([batch.RUSTC, *linked.FLAGS, "--crate-name=unit", source, "-o", obj],
                     env, folder / "stderr")
        pairs.append(((path / f"captured{index}/request").read_bytes(), obj.read_bytes()))
    if pairs[0][1] == pairs[1][1]:
        raise RuntimeError("Same-symbol mutation did not change object")
    return pairs


def replay(root, stats, mode, pairs):
    with worker(root, mode, 2, stats, mode, trace=True) as env, ThreadPoolExecutor(2) as pool:
        version = stats[mode]["version"].encode()
        for i in range(16):
            jobs = [pool.submit(submit, env, version, 2*i+j+1, pairs[j ^ (i % 2)]) for j in range(2)]
            for job in jobs:
                job.result()
    rows = events(root, mode)
    if len(rows) != 32 or len({r[1] for r in rows}) != 2:
        raise RuntimeError(f"Incomplete {mode} replay")
    trace = device_trace(root / f"{mode}.sqlite", rows, mode == "serial")
    stats[mode].update(trace)
    print(mode, trace["overlap_us"], flush=True)


def workspace(path, gated):
    """Four unchanged predicates, with optional dependency edges among crates."""
    path.mkdir()
    (path / "src").mkdir()
    deps = "".join(f'{lib} = {{path="{lib}"}}\n' for lib in LIBS)
    (path / "Cargo.toml").write_text('[workspace]\n[package]\nname="driver"\nversion="0.1.0"\n'
                                     'edition="2021"\n[dependencies]\n' + deps)
    expr = "+".join(f"{lib}::compute(9,3)" for lib in LIBS)
    (path / "src/main.rs").write_text('fn main(){println!("{}", ' + expr + ');}')
    for i, lib in enumerate(LIBS):
        folder = path / lib
        (folder / "src").mkdir(parents=True)
        dependency = f'{LIBS[i-1]} = {{path="../{LIBS[i-1]}"}}\n' if i and gated else ""
        (folder / "Cargo.toml").write_text(f'[package]\nname="{lib}"\nversion="0.1.0"\n'
                                            'edition="2021"\n[dependencies]\n' + dependency)
        (folder / "src/lib.rs").write_text(f"pub fn compute(x:u64,y:u64)->u64 {{ x+y+{i} }}")
    subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=path, check=True)


def trial(root, case, label, env, reference=None):
    if case == "classify":
        return real_rust.trial(root, label, dict(real_rust.environment(env["RUSTC_GPU_BACKEND"]), **{
            k: v for k, v in env.items() if k != "RUSTC_GPU_BACKEND"
        }), reference, capture=reference is None)
    path = root / label
    path.mkdir()
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        target = Path(tmp)
        settings = corpus.build_env(target)
        settings.update(real_rust.environment(env["RUSTC_GPU_BACKEND"], selector=SELECT))
        settings.update(env)
        if reference is None:
            settings.update(RUSTC_GPU_BACKEND=str(real_rust.SOURCE / "capture.py"),
                            CAPTURE_DIR=str(path), CAPTURE_WORKER=env["RUSTC_GPU_BACKEND"])
        result = baseline.invoke(corpus.build_command("driver", "release"), root / case,
                                 settings, path / "cargo")
        artifacts = [m for m in map(json.loads, (path / "cargo.jsonl").read_text().splitlines())
                     if m["reason"] == "compiler-artifact"]
        if any(m["fresh"] for m in artifacts) or sorted(m["target"]["name"] for m in artifacts) != ["driver", *LIBS]:
            raise RuntimeError(f"Unexpected fresh or missing artifact in {path}")
        corpus.check_output(target / "release/driver", [], "54")
        for lib in LIBS:
            archive, = (target / "release/deps").glob(f"lib{lib}-*.rlib")
            member, = [name for name in batch.control.output("ar", "t", archive).splitlines()
                       if name.endswith(".resident_gpu.rcgu.o")]
            data = subprocess.check_output(["ar", "p", archive, member])
            if data != ((reference or path) / lib / "worker.o").read_bytes():
                raise RuntimeError(f"Wrong GPU output for {lib}")
        return result


def compare_builds(root, stats):
    rng = random.Random(batch.SEED)
    cases = {"wide": 4, "gated": 4, "classify": 2}
    for case in cases:
        if case != "classify":
            workspace(root / case, case == "gated")
        trial(root, case, case + "-flat", dict(RUSTC_GPU_BACKEND=str(CPU), FLAT_THREADS="1"))
    with worker(root, "natural", 2, stats, trace=True) as env:
        for case in cases:
            trial(root, case, case + "-trace", dict(RUSTC_GPU_BACKEND=str(batch.CLIENT),
                  GPU_BATCH_SOCKET=env["GPU_BATCH_SOCKET"]), root / (case + "-flat"))
    rows = events(root, "natural")
    if len(rows) != sum(cases.values()):
        raise RuntimeError("Missing natural trace records")
    natural = device_trace(root / "natural.sqlite", rows, False)
    offset = 0
    for case, count in cases.items():
        nonces = {r[0] for r in rows[offset:offset+count]}
        natural[case] = overlap_us([k[:3] for k in natural["kernels"] if k[0] in nonces])
        offset += count
    stats["natural"].update(natural)
    print("natural overlap", {k:natural[k] for k in cases}, flush=True)
    stats["builds"] = {}
    with ExitStack() as stack:
        services = {
            "single": stack.enter_context(worker(root, "single", 1, stats)),
            "streams": stack.enter_context(worker(root, "streams", 2, stats)),
            "batch": stack.enter_context(batch.worker(root, "batch", 2, 500, stats,
                                                      ir_schedule="lanes", unit_schedule="block"))
        }
        seen = dict.fromkeys(services, 0)
        for case, count in cases.items():
            orders = [list(services)]
            for _ in range(5):
                order = rng.sample(list(services), 3)
                orders += [order, order[::-1]]
            rows = stats["builds"][case] = []
            for i, order in enumerate(orders):
                row = {}
                for name in order:
                    label = f"{case}-{i}-{name}"
                    settings = dict(RUSTC_GPU_BACKEND=str(batch.CLIENT),
                                    GPU_BATCH_SOCKET=services[name]["GPU_BATCH_SOCKET"])
                    sample = trial(root, case, label, settings, root / (case + "-flat"))
                    calls = events(root, name)[seen[name]:]
                    if len(calls) != count:
                        raise RuntimeError(f"Expected {count} submissions in {label}, got {calls}")
                    seen[name] += count
                    row[name] = dict(wall_ms=sample["wall_ns"]/1e6, calls=calls,
                                     jobs_per_s=1e9*count/sample["wall_ns"],
                                     accept_to_dispatch_us=[c[4]-c[3] for c in calls])
                rows.append(row)
            print(case, {name: median(r[name]["wall_ms"] for r in rows[1:]) for name in services}, flush=True)
    scratch = re.findall("GPU scratch bytes=(\\d+)", (root / "batch.stderr").read_text())
    stats["batch"]["max_scratch_bytes"] = max(map(int, scratch))


def main():
    batch.clear_worker_settings()
    root = Path(tempfile.mkdtemp(prefix="unit-streams-", dir=batch.RUNS))
    print(root, flush=True)
    identity = batch.manifest()
    identity.update(streamd=batch.digest(STREAM), cpu=batch.digest(CPU), state=baseline.snapshot(),
                    cargo_home=str(baseline.check_cargo_config(root)), nsys=batch.control.output("nsys", "--version"))
    (root / "manifest.json").write_text(json.dumps(identity, indent=2))
    stats = dict(seed=batch.SEED)
    try:
        pairs = captured(root)
        exercise_errors(root, stats, pairs)
        for mode in ("serial", "replay"):
            replay(root, stats, mode, pairs)
        compare_builds(root, stats)
        stats["complete"] = True
    finally:
        (root / "results.json").write_text(json.dumps(stats))


if __name__ == "__main__":
    main()
