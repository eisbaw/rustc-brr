"""Whole-crate GPU3 release compiler checks on GX10. Diagnostic timings only."""

from collections import Counter
import json
import os
from pathlib import Path
import re
import resource
import signal
import struct
import subprocess
import sys
import tarfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "whole-backend"))
import check
from check import RUSTC, WORKER, control, require, sha

PACKAGE = "adler2-2.0.1"
CHECKSUM = "320119579fcad9c21884f5c4861d16174d0e06250625266f50fe6898340abefa"
FLAGS = ["--edition=2021", "-O", "-Ccodegen-units=1", "-Zcross-crate-inline-threshold=never",
         "-Zinline-mir=yes", "-Zinline-mir-hint-threshold=200"]


def adler_source():
    registry = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo")) / "registry"
    (source,) = (registry / "src").glob(f"*/{PACKAGE}")
    archive = registry / "cache" / source.parent.name / f"{PACKAGE}.crate"
    require(sha(archive.read_bytes()) == CHECKSUM, "wrong crate archive")
    with tarfile.open(archive) as tar:
        for member in tar:
            if member.isfile() and member.name.startswith(PACKAGE + "/src/"):
                require((source.parent / member.name).read_bytes() == tar.extractfile(member).read(),
                        f"modified source {member.name}")
    return source / "src/lib.rs"


def build(root, name, source, mode, *, reject=None, panic="abort"):
    folder = root / mode
    folder.mkdir()
    rustc = control.RUSTC if mode == "control" else RUSTC
    backend = {"control": None, "llvm": "llvm", "gpu": WORKER}.get(mode)
    if mode == "record" or reject:
        backend = check.capture(folder)
    env = check.env_for(folder, name, backend)
    if backend:
        env["RUSTC_GPU_MEMORY"] = "1"
    command = [rustc, "--crate-name", name, "-Cembed-bitcode=no", "--crate-type=rlib", *FLAGS,
               f"-Cpanic={panic}", "--out-dir", folder, source]
    if mode == "record":
        command.append("-Zprint-mono-items=yes")
    elapsed = check.run(folder, command, env=env, reject=reject)
    rlib = folder / f"lib{name}.rlib"
    if reject:
        require(not rlib.exists() and not (folder / "request").exists(), "partial fallback")
    return rlib, elapsed


def member(rlib):
    names = check.members(rlib)
    require(len(names) == 3 and set(names[:2]) == {"lib.rmeta", "lib.rmeta-link"}
            and names[-1].endswith(".resident_gpu.rcgu.o"), names)
    return subprocess.check_output(["ar", "p", rlib, names[-1]])


def inspect(rlib, client, count, exports):
    folder = rlib.parent
    obj = member(rlib)
    data = (folder / "request").read_bytes()
    reply = (folder / "reply").read_bytes()
    require(obj == reply[:-16], "worker response is not the native object")
    file = folder / "result.o"
    file.write_bytes(obj)
    readelf = control.output("readelf", "-hSWsr", file)
    (folder / "readelf").write_text(readelf)
    native = control.output("objdump", "-dr", file)
    (folder / "native.asm").write_text(native)
    linked = control.output("objdump", "-d", client)
    magic, words, n, ops, cgus, local = struct.unpack_from("<6I", data)
    require(magic == 0x33555047 and words * 4 == len(data) and cgus == 1, "wrong GPU3 header")
    mono = (folder / "stdout").read_text().splitlines()
    require(len([s for s in mono if s.startswith("MONO_ITEM fn ")]) == count, mono)
    syms = [line.split() for line in control.output("nm", "--defined-only", file).splitlines()]
    funcs = {}
    calls = {}
    opcodes = Counter()
    static = imports = 0
    for i in range(n):
        kind, off, length, _, body, size, _, locals_, _, _, blocks, _ = struct.unpack_from(
            "<12I", data, 24 + i * 48)
        name = data[4*off:4*off + length-1].decode()
        if kind == 2:
            static += 1
        elif kind == 3:
            imports += 1
            require("panic" in name and name in readelf, name)
        else:
            require(kind == 1 and any(x[-2:] == ["t" if i < local else "T", name] for x in syms),
                    f"missing definition {name}")
            funcs[name] = dict(locals=locals_, blocks=blocks, ops=size)
            targets = re.findall(r"^.*\bbl\s+[0-9a-f]+ <" + re.escape(name) + r">$", linked, re.M)
            require(targets, f"no direct native call to {name} in linked program")
            calls[name] = targets
            for pc in range(size):
                opcodes[struct.unpack_from("<I", data, body*4 + pc*80)[0]] += 1
    require(len(funcs) == count and n - local - imports == exports, funcs)
    require(sum(opcodes.values()) == ops and opcodes[22] and opcodes[28], opcodes)
    require(readelf.count("R_AARCH64_CALL26") == opcodes[21] + opcodes[22] + opcodes[28]
            and "R_AARCH64_ABS64" in readelf, "missing call or panic relocations")
    (folder / "linked-calls.json").write_text(json.dumps(calls, indent=2))
    line, = (folder / "metrics").read_text().splitlines()
    info = dict(field.split("=") for field in line.split()[2:])
    require(int(info["upload"]) == len(data) and int(info["readback"]) == len(obj) + 8
            and int(info["elf"]) == len(obj) and int(info["items"]) == n, info)
    serial = subprocess.run([WORKER], input=data, capture_output=True, check=True, timeout=30,
                            env=dict(check.env_for(folder), GPU_SERIAL_PLAN="1"))
    require(serial.stdout == reply and b"plan_threads=1 " in serial.stderr, "serial replay")
    return dict(info, definitions=funcs, constants=static, imports=imports, opcodes=dict(opcodes),
                object_sha=sha(obj), input_sha=sha(data), serial_identical=True,
                profile=check.profile(folder, info, memory=True))


def link(rlib, source, rustc):
    folder = rlib.parent
    client = folder / "client"
    subprocess.run([rustc, "--edition=2021", "-O", "-Cpanic=abort", "--extern",
                    f"subject={rlib}", source, "-o", client], check=True,
                   env=check.env_for(folder), timeout=120)
    return client


def abort(client, args, expected):
    result = subprocess.run([client, *args], env=dict(check.env_for(client.parent), RUST_BACKTRACE="0"),
                            capture_output=True, timeout=30)
    text = result.stderr.decode()
    require(result.returncode == -signal.SIGABRT and expected in text, (result.returncode, text))
    (client.parent / ("abort-" + "".join(args))).write_text(text)
    return text.split("panicked at ", 1)[1].split("\nnote:")[0]


def compare(root, name, source, consumer, count, exports):
    root.mkdir()
    samples = {}
    expected = None
    for mode in ("control", "llvm", "gpu"):
        rlib, elapsed = build(root, name, source, mode)
        client = link(rlib, consumer, control.RUSTC if mode == "control" else RUSTC)
        start = time.monotonic_ns()
        values = subprocess.check_output([client], timeout=30)
        wall = time.monotonic_ns() - start
        (rlib.parent / "values").write_bytes(values)
        messages = {}
        if name == "state":
            messages["bounds"] = abort(client, ["bounds"], "the len is 3 but the index is 4")
            messages["split"] = abort(client, ["split"], "mid > len")
        else:
            require(len(values.splitlines()) == 78, "missing checksum cases")
        if expected is None:
            expected = values, messages
        require((values, messages) == expected, f"output or panic parity {mode}: {messages}")
        samples[mode] = dict(rustc_ns=elapsed, consumer_ns=wall, binary_bytes=client.stat().st_size,
                             archive_bytes=rlib.stat().st_size, output_sha=sha(values), aborts=messages)
    record, _ = build(root, name, source, "record")
    require(member(record) == member(rlib), "diagnostic capture changed object")
    return dict(samples=samples, source=str(source), source_sha=sha(source.read_bytes()),
                **inspect(record, client, count, exports))


def negative(root):
    root.mkdir()
    build(root, "state", HERE / "state.rs", "unwind", reject="requires panic=abort", panic="unwind")
    probe = root / "probe.rs"
    probe.write_text("pub fn identity(x:bool)->bool{x}")
    build(root, "probe", probe, "boolean", reject="unsupported ABI scalar")
    probe.write_text("pub fn divide(x:u64,y:u64)->u64{x/y}")
    build(root, "probe", probe, "assert", reject="assertion")
    changed = (HERE / "state.rs").read_text().replace("weight((7, 42))", "weight((7, 41))")
    probe.write_text(changed)
    rlib, _ = build(root, "state", probe, "gpu")
    client = link(rlib, HERE / "state_client.rs", RUSTC)
    msg = abort(client, [], "left: 48")
    require("right: 49" in msg, msg)
    return dict(rejected=["panic=unwind", "boolean ABI", "unhandled assertion"], mutation=msg)


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    root = check.begin("whole-memory-")
    results = dict(flags=FLAGS + ["-Cpanic=abort"], package_sha=CHECKSUM)
    results["adler2"] = compare(root / "adler2", "adler2", adler_source(),
                                HERE / "adler_client.rs", 4, 3)
    results["state"] = compare(root / "state", "state", HERE / "state.rs",
                               HERE / "state_client.rs", 6, 4)
    results["negative"] = negative(root / "negative")
    (root / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print("PASS", root)


if __name__ == "__main__":
    main()
