"""Account for actual grids. Keep deliberate co-arrivals out of Cargo timing."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from pathlib import Path
import secrets
import socket
import struct
import subprocess
import sys
import time

from resident import CLIENT, check, fields, require

FRAME = struct.Struct("<68sIQQII")
FLAGS = 31 << 3


def metrics(service, rows, failed=0):
    grids = {}
    for line in service.log.read_text().splitlines():
        if line.startswith("grid "):
            grid = {k: int(v) for k, v in fields(line).items()}
            grids[grid["nonce"]] = grid
    batches = {}
    for row in rows:
        require(row["magic"] == "37555047" and row["flags"] == FLAGS, row)
        row.update(grids[row["nonce"]])
        require(row["received"] <= row["begin"] <= row["ready"] <= row["issue"]
                <= row["published"] <= row["complete"] <= row["finish"], row)
        batches.setdefault(row["batch"], []).append(row)
        row.update(prepare_us=row["ready"] - row["begin"], hold_us=row["issue"] - row["ready"],
                   latency_us=row["finish"] - row["sent"])
    require(sum(group[0]["size"] for group in batches.values()) == len(rows) + failed,
            "incomplete grid membership")
    start = min(r["sent"] for r in rows)
    first, last = min(r["published"] for r in rows), max(r["published"] for r in rows)
    finish = max(r["finish"] for r in rows)
    for row in rows:
        row["after_first_us"] = row["published"] - first
    return dict(rows=rows, sizes=[g[0]["size"] for g in batches.values()],
                key_us=sum(g[0]["key_us"] for g in batches.values()),
                first_us=first-start, last_us=last-start, finish_us=finish-start,
                units_per_s=len(rows)*1e6/(finish-start))


def burst(service, jobs):
    """Fill all but the final word, then release sockets back to back."""
    before = len(service.rows())
    with ExitStack() as stack:
        pending = []
        for request, reply in jobs:
            s = stack.enter_context(socket.socket(socket.AF_UNIX))
            s.settimeout(10)
            frame = (service.version.encode(), len(request), secrets.randbits(64),
                     time.monotonic_ns() // 1000, FLAGS, 0)
            s.connect(service.env["GPU_WHOLE_SOCKET"])
            s.sendall(FRAME.pack(*frame) + request[:-4])
            pending.append((s, frame, request[-4:], reply))
        start = time.monotonic_ns()
        for s, _, tail, _ in pending:
            s.sendall(tail)
        for s, frame, _, reply in pending:
            stream = stack.enter_context(s.makefile("rb"))
            header = stream.read(FRAME.size)
            if reply is None:
                require(not header, "published failed peer")
                continue
            require(header == FRAME.pack(frame[0], len(reply), *frame[2:]), "wrong peer")
            require(stream.read(len(reply)) == reply, "switched ELF")
        elapsed = (time.monotonic_ns() - start) // 1000
    failed = sum(reply is None for _, reply in jobs)
    rows = service.completed(before + len(jobs) - failed)[before:]
    return dict(metrics(service, rows, failed), release_to_reply_us=elapsed)


def switch(root, pair):
    """Cross two real client response envelopes before either accepts an object."""
    path = root / "switch"
    env = dict(check.env_for(root), GPU_WHOLE_SOCKET=str(path), GPU_SSA_MASK="31")
    with ExitStack() as stack:
        listener = stack.enter_context(socket.socket(socket.AF_UNIX))
        listener.settimeout(10)
        listener.bind(str(path))
        listener.listen()
        pool = stack.enter_context(ThreadPoolExecutor(2))
        peers = []
        for request, reply in pair:
            task = pool.submit(subprocess.run, [CLIENT], env=env, input=request,
                               capture_output=True, timeout=15)
            s = stack.enter_context(listener.accept()[0])
            s.settimeout(10)
            stream = stack.enter_context(s.makefile("rb"))
            frame = FRAME.unpack(stream.read(FRAME.size))
            require(stream.read(len(request)) == request, "client framing")
            peers.append((task, s, FRAME.pack(frame[0], len(reply), *frame[2:])))
        for (_, s, _), (_, _, wrong) in zip(peers, reversed(peers)):
            s.sendall(wrong)
        for task, _, _ in peers:
            p = task.result()
            require(p.returncode and not p.stdout and b"identity mismatch" in p.stderr,
                    "switched envelope accepted")
    path.unlink()


def survivor(root):
    """Match the failed prologue probe with a similarly small, valid GPU7 job."""
    root.mkdir()
    src = root / "lib.rs"
    src.write_text("pub fn f(x:u64)->u64 { x.wrapping_add(1) }")
    env = check.env_for(root, "survivor", check.capture(root))
    env.update(RUSTC_GPU_INSTANCES="1", RUSTC_GPU_WIDE="survivor", GPU_SSA_MASK="31")
    check.run(root, [check.RUSTC, "-O", "--edition=2021", "--crate-name=survivor",
              "-Cembed-bitcode=no", "--crate-type=lib", "--out-dir", root, src], env=env)
    return (root / "request").read_bytes(), (root / "reply").read_bytes()


def exercise(root, services, captures, rng):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "whole-instances"))
    import faults
    switch(root, [captures["probe0"], captures["probe1"]])
    failure = (faults.wide_arguments(root / "oversize"), None)
    compact = services["compact"]
    row = burst(compact, [failure, survivor(root / "survivor")])
    require(row["sizes"] == [2] and "stage rejected object" in (compact.path / "stderr").read_text(),
            "failed peer did not share a grid with the survivor")
    (root / "isolation.json").write_text(json.dumps(dict(row, rejected_swaps=2)))
    with (root / "bursts.jsonl").open("x", buffering=1) as log:
        for n in (1, 2, 4, 8):
            for skew in range(1 if n == 1 else 2):
                names = ["itertools" if skew and i % 2 else f"probe{i}" for i in range(n)]
                for trial in range(3):
                    for mode in rng.sample(list(services), len(services)):
                        row = burst(services[mode], [captures[k] for k in names])
                        print(json.dumps(dict(row, mode=mode, trial=trial, names=names)), file=log)
