"""Submit distinct independent GPU7 programs to a shared resident compiler."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import os
from pathlib import Path
import random
import re
import runpy
import secrets
import socket
from statistics import median
import struct
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "compiler-program"))
program = runpy.run_path(str(HERE.parent / "compiler-program/run.py"))
from inputs import STOCK, FORK, control, write, sha, require
import resident, tracing

FRAME = program["FRAME"]
read = program["read"]
cargo = program["cargo"]
clock = time.monotonic_ns
WIDTHS = (1, 2, 4, 8)
N = 8


def digest(path):
    return sha(path.read_bytes())


def fixture(root, base):
    record = read(base / "attempts/trace-typed-gpu/compiler.dispatch")
    args = record["command"]
    require(Path(args[0]) == STOCK and args.count("compiler/src/main.rs") == 1, args)
    src = Path(record["cwd"]) / "compiler/src/main.rs"
    require(
        src == base / "project/compiler/src/main.rs"
        and src.read_bytes()
        == (cargo.corpus.SUITE / "compiler/src/main.rs").read_bytes(),
        src,
    )
    source = src.read_text()
    point = "value + u64::"
    require(source.count(point) == 1, src)
    work = []
    for i in range(N):
        f = root / f"consumer-{i}.rs"
        f.write_text(source.replace(point, f"value + {i} + u64::" if i else point))
        work.append(f)
    options = {}
    proof = read(base / "results.json")["proof"]
    for mode, tag in (("typed", "trace-typed-gpu"), ("stock", "steady-0-stock")):
        flags = [s.replace("/trace-typed-gpu/", "/" + tag + "/") for s in args[1:]]
        deps = [
            Path(s.split("=", 1)[1])
            for s in flags
            if s.startswith(("rustc_lexer=", "bench_input="))
        ]
        require(
            {f.name: digest(f) for f in deps} == proof[mode + "-native"]["deps"], deps
        )
        options[mode] = flags
    return work, options


def compile_one(path, source, args, mode, server=None):
    path.mkdir()
    cmd = [
        str(STOCK if mode == "stock" else FORK),
        *args,
        "--sysroot",
        str(control.SYSROOT),
    ]
    cmd[cmd.index("compiler/src/main.rs")] = str(source)
    cmd[cmd.index("--out-dir") + 1] = str(path)
    env = cargo.delivery.build_env(path)
    if mode == "capture":
        env.update(program["program_env"](resident.check.capture(path)))
    elif server:
        env.update(program["program_env"](resident.CLIENT, server))
    start = clock()
    r = subprocess.run(cmd, capture_output=True, env=env, timeout=60)
    end = clock()
    (path / "out").write_bytes(r.stdout)
    (path / "err").write_bytes(r.stderr)
    require(not r.returncode, (path, r.stderr[-1200:]))
    return dict(cmd=cmd, start_ns=start, end_ns=end)


def product(path, i, row, reference=None):
    (exe,) = [f for f in path.glob("compiler-*") if not f.suffix]
    cargo.check_binary(path, exe, row, i, False, False, False)
    if reference:
        require(row["binary"] == reference["binary"], path)
    err = (path / "err").read_text()
    if reference and "request" in reference:
        (nonce,) = re.findall(r"^GPU resident nonce=(\d+)", err, re.M)
        row["nonce"] = int(nonce)
        (receipt,) = [
            resident.fields(s[4:])
            for s in err.splitlines()
            if s.startswith("GPU receipt ")
        ]
        require(
            (receipt["request"], receipt["object"])
            == (reference["request"], reference["object"]),
            path,
        )
    elif reference:
        require("GPU receipt" not in err, path)
    write(path / "product.json", row)


def capture(root, sources, options):
    rows = {}
    packets = []
    for mode in ("stock", "capture"):
        folder = root / mode
        folder.mkdir()
        rows[mode] = []
        for i, src in enumerate(sources):
            d = folder / str(i)
            row = compile_one(
                d, src, options["stock" if mode == "stock" else "typed"], mode
            )
            if mode == "capture":
                data, reply = [(d / k).read_bytes() for k in ("request", "reply")]
                require(data[:4] == b"GPU7" and reply[:4] == b"\x7fELF", d)
                request, obj = struct.unpack("<QQ", reply[-16:])
                row.update(
                    request=f"{request:016x}",
                    object=f"{obj:016x}",
                    input=sha(data),
                    reply=sha(reply),
                )
                packets.append((data, reply))
            product(d, i, row)
            rows[mode].append(row)
    for k in ("request", "object", "binary"):
        require(len({x[k] for x in rows["capture"]}) == N, k)
    return rows, packets


def ready(server, packets, width):
    # The same client thread queues all requests in a wave before waiting
    # for any response. No interpreter threads compete to launch kernels.
    start = clock()
    receipts = []
    for first in range(0, N, width):
        with ExitStack() as stack:
            active = []
            for data, expected in packets[first : first + width]:
                s = stack.enter_context(socket.socket(socket.AF_UNIX))
                s.settimeout(35)
                s.connect(server.env["GPU_WHOLE_SOCKET"])
                pid, uid, _ = struct.unpack(
                    "3i", s.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
                )
                require((pid, uid) == (server.pid, os.geteuid()), "worker identity")
                nonce = secrets.randbits(64) or 1
                header = (
                    server.version.encode(),
                    len(data),
                    nonce,
                    clock() // 1000,
                    31 << 3,
                    0,
                )
                s.sendall(FRAME.pack(*header) + data)
                s.shutdown(socket.SHUT_WR)
                active.append((s, header, expected))
            for s, h, expected in active:
                with s.makefile("rb") as f:
                    header = f.read(FRAME.size)
                    require(
                        header == FRAME.pack(h[0], len(expected), *h[2:]),
                        "crossed response",
                    )
                    require(
                        f.read(len(expected)) == expected and not f.read(1),
                        "different ELF",
                    )
                receipts.append(h[2])
    return dict(total_ns=clock() - start, nonces=receipts)


def compile_all(folder, pool, server, mode, sources, options, width, refs):
    folder.mkdir()
    start = clock()
    rows = []
    for i in range(0, N, width):
        jobs = [
            pool.submit(
                compile_one,
                folder / str(j),
                sources[j],
                options["typed" if server else "stock"],
                mode,
                server,
            )
            for j in range(i, i + width)
        ]
        rows.extend(j.result() for j in jobs)
    elapsed = clock() - start
    for i, row in enumerate(rows):
        product(folder / str(i), i, row, refs["capture" if server else "stock"][i])
    return dict(
        total_ns=elapsed, nonces=[r["nonce"] for r in rows if "nonce" in r], builds=rows
    )


def bind(server, rows, tags, refs):
    events = server.rows()
    by = {r["nonce"]: r for r in events}
    require(len(by) == len(events) == len(tags) * N, server.path)
    for t in tags:
        sample = rows[t]
        calls = [by.pop(n) for n in sample["nonces"]]
        for x, ref in zip(calls, refs["capture"], strict=True):
            require(
                x["flags"] == 248
                and all(x[k] == ref[k] for k in ("request", "object")),
                x,
            )
        sample["span_us"] = max(x["complete"] for x in calls) - min(
            x["begin"] for x in calls
        )
    require(not by, server.path)


def profile(root, exe, packets, refs, mode, workload=None):
    label = ("source-" if workload else "") + mode
    with resident.Service(
        root / ("trace-" + label),
        executable=exe,
        slots=N,
        mode=mode,
        warm=True,
        trace=True,
    ) as server:
        if workload:
            sources, options = workload
            with ThreadPoolExecutor(max_workers=N) as pool:
                trials = {
                    i: compile_all(
                        root / f"{label}-{i}",
                        pool,
                        server,
                        mode,
                        sources,
                        options,
                        N,
                        refs,
                    )
                    for i in range(8)
                }
        else:
            trials = {i: ready(server, packets, N) for i in range(8)}
    bind(server, trials, list(trials), refs)
    report = tracing.inspect(server, sum(r["total_ns"] for r in trials.values()))
    starts = []
    occupancy = {}
    for nonce, start, end, *_ in report["kernels"]:
        starts.extend([(start, 1, nonce), (end, -1, nonce)])
    live = set()
    peak = 0
    last = 0
    for at, change, n in sorted(starts):
        if live and at > last:
            occupancy[len(live)] = occupancy.get(len(live), 0) + at - last
            peak = max(peak, len(live))
        last = at
        if change == 1:
            live.add(n)
        else:
            live.remove(n)
    require(not live and sum(occupancy.values()) == report["kernel_union_ns"], label)
    report.update(peak=peak, requests=trials, concurrency_ns=occupancy)
    print("trace", label, "peak", peak, "overlap us", report["overlap_us"], flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("programs", type=Path)
    base = parser.parse_args().programs.resolve(strict=True)
    pin = control.preflight()
    pin["candidate"] = control.verified_candidate(FORK, pin["fork"])
    old = read(base / "identity.json")
    for k in ("fork", "sysroot_sha256", "rustc_sha256", "corpus_sha256"):
        require(old[k] == pin[k], k)
    require(old["candidate"]["sha256"] == pin["candidate"]["sha256"], "fork compiler")
    root = Path(tempfile.mkdtemp(prefix=HERE.name + "-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    sources, options = fixture(root, base)
    exes = {d: control.ROOT / "runs/program" / d for d in ("cpu", "gpu")}
    for exe in exes.values():
        require(control.output(exe, "--version") == control.worker_sources(), exe)
    report = dict(
        pin=pin,
        base=base,
        workers={k: digest(v) for k, v in exes.items()},
        affinity=sorted(os.sched_getaffinity(0)),
    )
    write(root / "identity.json", report)
    report["references"], packets = capture(root, sources, options)
    refs = report["references"]
    report["traces"] = {
        k: profile(root, exes["gpu"], packets, refs, k) for k in ("serial", "live")
    }
    report["traces"]["source-live"] = profile(
        root, exes["gpu"], packets, refs, "live", (sources, options)
    )
    write(root / "progress.json", report)
    rng = random.Random(129)
    rows = report["samples"] = {}
    servers = {}
    tags = {}
    with ExitStack() as stack:
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=N))
        for mode in ("cpu", "gpu", "serial"):
            srv = resident.Service(
                root / mode,
                executable=exes["cpu" if mode == "cpu" else "gpu"],
                slots=N,
                mode="serial" if mode == "serial" else "live",
                warm=True,
            )
            servers[mode] = stack.enter_context(srv)
            tags[mode] = []
            if mode == "cpu":
                require(
                    not re.search(
                        "cuda|nvidia", Path(f"/proc/{srv.pid}/maps").read_text(), re.I
                    ),
                    "GPU in CPU worker",
                )
        for stage, repeats in (("ready", 9), ("compile", 3)):
            choices = [
                (mode, width)
                for mode in (*servers, *(() if stage == "ready" else ("stock",)))
                for width in WIDTHS
            ]
            for i in range(repeats + 1):
                for mode, width in rng.sample(choices, len(choices)):
                    key = f"{stage}-{mode}-{width}-{i}"
                    srv = servers.get(mode)
                    if srv:
                        srv.check_identity()
                        tags[mode].append(key)
                    if stage == "ready":
                        rows[key] = ready(srv, packets, width)
                    else:
                        rows[key] = compile_all(
                            root / key, pool, srv, mode, sources, options, width, refs
                        )
                print(stage, i, flush=True)
                write(root / "progress.json", report)
    report["services"] = {k: s.stats for k, s in servers.items()}
    for k, srv in servers.items():
        bind(srv, rows, tags[k], refs)
    summary = report["medians"] = {}
    for phase, repeats in (("ready", 9), ("compile", 3)):
        for w in WIDTHS:
            times = {
                m: [
                    rows[f"{phase}-{m}-{w}-{i}"]["total_ns"]
                    for i in range(1, repeats + 1)
                ]
                for m in (
                    ["gpu", "serial", "cpu"]
                    if phase == "ready"
                    else ["gpu", "serial", "cpu", "stock"]
                )
            }
            paired = {
                k: median(a / b for a, b in zip(v, times["gpu"]))
                for k, v in times.items()
            }
            summary[f"{phase}-{w}"] = dict(
                ms={k: median(v) / 1e6 for k, v in times.items()}, paired=paired
            )
            print(phase, w, summary[f"{phase}-{w}"])
    write(root / "results.json", report)


if __name__ == "__main__":
    main()
