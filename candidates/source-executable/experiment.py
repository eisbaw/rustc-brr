"""Common checks for direct source-to-executable and Cargo runs on GX10."""

import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time

import programs
import inspect_elf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "whole-batch"))
from resident import Service, graph, control, check, require, sha
import tracing

DRIVER = check.WORKER.with_name("source-driver")
FLAT = check.WORKER.with_name("source-flat")
CLOCK = time.monotonic_ns
CORES = [5, 6, 7, 8, 9, 15, 16, 17]
MASK = 30


def write(path, data):
    path.write_text(json.dumps(data, default=str, indent=2) + "\n")


def setup(prefix, driver=DRIVER):
    info = control.preflight()
    info["candidate"] = control.verified_candidate(check.RUSTC, info["fork"])
    info["native"] = control.worker_sources()
    info["binaries"] = {}
    for binary in (driver, FLAT, check.WORKER):
        require(control.output(binary, "--version") == info["native"], binary)
        info["binaries"][binary.name] = sha(binary.read_bytes())
    os.sched_setaffinity(0, CORES)
    info.update(
        cores=sorted(os.sched_getaffinity(0)),
        mask=MASK,
        seed=programs.SEED,
        inputs=programs.INPUTS,
    )
    root = Path(tempfile.mkdtemp(prefix=prefix + "-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    write(root / "inputs.json", info)
    return root


def service(directory, mode, slots, trace=False):
    return Service(
        directory,
        slots=slots,
        large=True,
        warm=True,
        trace=trace,
        mode="serial" if mode == "serial" else "live",
        executable=FLAT if mode == "cpu" else check.WORKER,
    )


def request(crate, source):
    src = source.encode()
    payload = crate.encode() + src
    words = 6 + (len(payload) + 3) // 4
    return struct.pack(
        "<4s5I", b"SRC6", words, len(src), len(crate), 0, 0
    ) + payload.ljust(4 * (words - 6), b"\0")


def validate(row, name, source, raw):
    packet = request(name, source)
    require(
        row["magic"] == "36435253"
        and row["flags"] == MASK << 3
        and row["upload"] == len(packet)
        and row["request"] == graph.fingerprint(packet),
        row,
    )
    require(row["elf"] == len(raw) and row["object"] == graph.fingerprint(raw), row)
    return inspect_elf.inspect(raw, source, name)


def execute(exe, index=None):
    outputs = {}
    times = []
    for n in programs.INPUTS:
        start = CLOCK()
        p = subprocess.run([exe] + ["x"] * (n - 1), capture_output=True, timeout=10)
        times.append(CLOCK() - start)
        require(not p.returncode and not p.stderr, (exe, p))
        outputs[n] = p.stdout.decode()
        if index is not None:
            require(outputs[n] == programs.value(n, index), (exe, n, outputs[n]))
    require(len(set(outputs.values())) > 1, outputs)
    return dict(outputs=outputs, runtime_ns=times)


def trace(srv, ns):
    data = tracing.inspect(srv, ns)
    totals = {}
    for _, start, end, _, name, *_ in data["kernels"]:
        totals[name] = totals.get(name, 0) + end - start
    data["totals_ns"] = totals
    return data
