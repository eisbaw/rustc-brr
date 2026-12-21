"""TASK-055: clean release Cargo, complete native ownership, source provenance and cost."""

from collections import Counter
from contextlib import nullcontext
from pathlib import Path
import json
import random
import re
import struct
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "source-cargo"))
from source_graph import (
    Service,
    CLIENT,
    graph,
    check,
    control,
    require,
    sha,
    baseline,
    corpus,
    resident,
)
import confirmation
import sampling
import tracing
from probe import patch
from native_owner import Ownership

LIB, BIN = "bench_input", "tiny"
FLAT = check.WORKER.with_name("source-flat")
SOURCE = "bench-input/src/lib.rs"
ARGS, VALUE = corpus.cases()[BIN]


def save(path, result):
    path.write_text(json.dumps(result, indent=2) + "\n")


def environment(target, backend=CLIENT, mask=31):
    env = graph.env(target, "disabled")
    env.update(RUSTC_GPU_PROGRAM=BIN, RUSTC_GPU_BACKEND=str(backend))
    if backend != "llvm":
        env.update(RUSTC_GPU_SOURCE_RLIB=LIB, RUSTC_GPU_SOURCE_CONSTANT=LIB, GPU_SSA_MASK=str(mask))
    return env


def one(stderr, prefix):
    (item,) = [
        resident.fields(line[4:])
        for line in stderr.splitlines()
        if line.startswith("GPU " + prefix + " ")
    ]
    return item


def constant(stderr, path, width, value):
    lib = one(stderr, "library")
    require(
        lib["exports"] == lib["linked"] == "1"
        and lib["source_bodies"] == lib["source_mir_keys"] == "0",
        lib,
    )
    info = one(stderr, "constant")
    source = path.read_bytes()
    words = (56 + len(source) + 3) // 4
    scope = lib["scope"].encode()
    message = struct.pack("<4s5I32s", b"SRC5", words, len(source), 32, 0, 0, scope)
    request = message + source.ljust(4 * words - 56, b"\0")
    interface = struct.pack("<4s32sIIIQ", b"API5", scope, source.index(b"BIAS"), 4, width, value)
    require(
        one(stderr, "scalar") == dict(name="BIAS", type=f"u{8 * width}", value=str(value))
        and info["crate"] == LIB
        and info["request"] == graph.fingerprint(request)
        and info["interface"] == graph.fingerprint(interface),
        "wrong constant provenance",
    )
    return info, lib, request, interface


def physical(row, stderr, requests, source, mask, width=4, value=1):
    """Check time, nonce and receipt identity for each actual dispatch."""
    info, lib, data, interface = constant(stderr, source, width, value)
    native = graph.receipts(stderr, [BIN])[BIN]
    require(len(requests) == 2, "missing or duplicate dispatch")
    for event, rec, magic, size, key in zip(
        requests, [info, native], [b"SRC5", b"GPU7"], ["metadata", "elf"], ["interface", "object"]
    ):
        require(
            bytes.fromhex(event["magic"])[::-1] == magic
            and event["flags"] == (mask << 3 if mask else 256)
            and event["request"] == rec["request"]
            and event[key] == rec[key]
            and row["start_us"]
            <= event["sent"]
            <= event["received"]
            <= event["begin"]
            <= event["complete"]
            <= row["end_us"],
            event,
        )
        line = f"GPU resident nonce={event['nonce']} bytes={event[size] + 16}"
        require(stderr.splitlines().count(line) == 1, line)
    require(
        "elf" not in requests[0]
        and "object" not in requests[0]
        and requests[0]["metadata"] == len(interface)
        and requests[0]["upload"] == len(data),
        "spurious native constant",
    )
    row.update(
        receipts=requests, source=lib, program=one(stderr, "program"), mir=one(stderr, "wide")
    )


def execute(program, args):
    p = subprocess.run(
        ["/bin/bash", "-c", 'ulimit -c 0; exec "$@"', "trial", program, *args],
        capture_output=True,
        timeout=10,
    )
    return p.returncode, p.stdout, re.sub(rb"\(\d+\)", b"(pid)", p.stderr)


def outputs(binary, stock, cases=None):
    rows = []
    for arg in cases or [
        [],
        ["x"],
        ["-1"],
        ["18446744073709551616"],
        ["α"],
        ["0"],
        ["+123"],
        ["0007"],
        ["100", "ignored"],
        ["65536"],
        ["1000000"],
    ]:
        actual = execute(binary, arg)
        require(actual == execute(stock, arg), (arg, actual))
        rows.append(
            dict(args=arg, status=actual[0], out=actual[1].decode(), err=actual[2].decode())
        )
    require({r["status"] for r in rows} == {0, 101}, rows)
    return rows


def replay(folder, request, reply):
    """Exercise metadata-only and native mapped output under the same CUDA tools."""
    logs = {}
    for tool in ("memcheck", "synccheck", "racecheck"):
        log = folder / f"{tool}.log"
        cmd = [
            "compute-sanitizer",
            "--tool",
            tool,
            "--error-exitcode",
            "42",
            "--log-file",
            log,
            check.WORKER,
        ]
        p = subprocess.run(
            cmd,
            input=request,
            capture_output=True,
            timeout=120,
            env=dict(check.env_for(folder), GPU_SSA_MASK="31"),
        )
        marker = (
            "RACECHECK SUMMARY: 0 hazards" if tool == "racecheck" else "ERROR SUMMARY: 0 errors"
        )
        require(
            not p.returncode and p.stdout == reply and marker in log.read_text(),
            (tool, p.returncode, p.stderr),
        )
        logs[tool] = sha(log.read_bytes())
    return logs


def captured(root, work, mask):
    """Untimed capture uses the real worker, preserving both unmodified payloads."""
    root.mkdir()
    folder = root / "device"
    folder.mkdir()
    for name in ("SRC5", "GPU7"):
        (folder / name).mkdir()
        check.capture(folder / name)
    wrapper = folder / "record"
    wrapper.write_text(
        f"""#!{sys.executable}
from pathlib import Path
import sys, subprocess
data = sys.stdin.buffer.read()
cmd = Path(__file__).parent / {{b'SRC5':'SRC5', b'GPU7':'GPU7'}}[data[:4]] / 'record'
subprocess.run([cmd], input=data, check=True)
"""
    )
    wrapper.chmod(0o755)
    objects = set()
    monos = []
    for mode in ("stock", "llvm", "device"):
        out = root / mode
        out.mkdir(exist_ok=True)
        target = out / "target"
        env = (
            environment(target, wrapper, mask)
            if mode == "device"
            else environment(target, "llvm")
            if mode == "llvm"
            else graph.env(target, "stock")
        )
        env["RUSTFLAGS"] = "-Csave-temps -Zprint-mono-items=yes"
        if mode == "llvm":
            env["RUSTFLAGS"] += " -Cno-prepopulate-passes -Zinline-llvm=no"
        check.run(out, corpus.build_command(BIN, "release")[:-1], env=env, cwd=work)
        monos.append(
            sorted(
                line
                for line in (out / "stdout").read_text().splitlines()
                if line.startswith("MONO_ITEM ")
            )
        )
        if mode == "llvm":
            for obj in (target / "release/deps").glob("tiny*.o"):
                objects.update(graph.text_symbols(obj))
    require(monos[0] and monos[1] == monos[2], "different matched LLVM mono placements")
    require(
        [x.split(" @@ ")[0] for x in monos[0]] == [x.split(" @@ ")[0] for x in monos[1]],
        "different pristine mono items",
    )
    stderr = (folder / "stderr").read_text()
    _, _, data, interface = constant(stderr, work / SOURCE, 4, 1)
    require(
        data == (folder / "SRC5/request").read_bytes()
        and interface == (folder / "SRC5/reply").read_bytes()[:-16],
        "constant reply",
    )
    native = graph.receipts(stderr, [BIN])[BIN]
    request = (folder / "GPU7/request").read_bytes()
    (obj,) = (target / "release/deps").glob("tiny*.resident_gpu*.o")
    require(
        obj.read_bytes() == (folder / "GPU7/reply").read_bytes()[:-16]
        and native["request"] == graph.fingerprint(request),
        "native reply",
    )
    ownership = Ownership(obj)
    ownership.request = graph.fingerprint(request)
    ownership.counters = resident.verified_counter(one(stderr, "ssa"), native)
    require(native["object"] == ownership.obj, "wrong object")
    binary = target / "release" / BIN
    audit = ownership.audit(folder, obj, binary, request, objects, len(monos[0]))
    audit.update(mono=monos[0], request=native["request"], object=native["object"])
    if mask:
        for name in ("SRC5", "GPU7"):
            directory = folder / name
            audit[name] = replay(
                directory, (directory / "request").read_bytes(), (directory / "reply").read_bytes()
            )
    return ownership, audit


def reject(action, expected):
    try:
        action()
    except RuntimeError as err:
        require(expected in str(err), err)
        return str(err)
    raise RuntimeError(f"negative control passed: {expected}")


def timed_build(folder, work, mode, service, target, mask, profile, dirty, package, environment):
    folder.mkdir(exist_ok=True)
    lifecycle = Service(folder / "daemon") if mode == "cold" else nullcontext(service)
    with lifecycle as service:
        if service:
            if mode != "cold":
                service.check_identity()
            start = len(service.rows())
            env = dict(environment(target, mask=mask), **service.env)
        elif mode == "llvm":
            env = environment(target, "llvm")
        else:
            env = graph.env(target, mode)
        if profile:
            env["RUSTFLAGS"] = f"-Zself-profile={folder}"
        begin = time.monotonic_ns() // 1000
        row = baseline.invoke(corpus.build_command(package, "release"), work, env, folder / "cargo")
        row.update(start_us=begin, end_us=time.monotonic_ns() // 1000)
    if mode == "cold":
        row.update(service=service.stats, cold_ns=service.stats["elapsed_ns"])
    units = [
        m
        for m in map(json.loads, (folder / "cargo.jsonl").read_text().splitlines())
        if m["reason"] == "compiler-artifact"
    ]
    stderr = (folder / "cargo.stderr").read_text()
    requests = service.completed(start + len(dirty))[start:] if service else []
    return row, units, stderr, service, requests


def build(
    folder,
    work,
    mode,
    owner=None,
    service=None,
    *,
    target=None,
    mask=31,
    profile=False,
    dirty=(LIB, BIN),
    width=4,
    value=1,
    delta=0,
):
    target = target or folder / "target"
    row, units, stderr, service, requests = timed_build(
        folder, work, mode, service, target, mask, profile, dirty, BIN, environment
    )
    require(
        [u["target"]["name"] for u in units] == [LIB, BIN]
        and [u["target"]["name"] for u in units if not u["fresh"]] == list(dirty),
        units,
    )
    if service:
        if len(dirty) == 2:
            physical(row, stderr, requests, work / SOURCE, mask, width, value)
            if owner:
                require(
                    requests[1]["object"] == owner.obj and requests[1]["request"] == owner.request,
                    "native receipt changed",
                )
                stats = [
                    resident.fields(line[4:])
                    for line in (service.path / "stderr").read_text().splitlines()
                    if line.startswith(("CPU ssa ", "GPU ssa "))
                ]
                counters = resident.verified_counter(stats[-1], requests[1])
                require(counters == owner.counters, "optimizer schedule differs")
                row["ssa"] = counters
        (archive,) = [p for p in units[0]["filenames"] if p.endswith(".rlib")]
        row["archive"] = archive
        require(
            control.output("ar", "t", archive).splitlines() == ["lib.rmeta", "lib.rmeta-link"],
            "unexpected native member",
        )
    else:
        require("GPU " not in stderr, "CPU dispatched")
    binary = target / "release" / BIN
    if owner:
        owner.linked(binary)
    corpus.check_output(binary, ARGS, VALUE + delta)
    row.update(executable=sha(binary.read_bytes()), bytes=binary.stat().st_size)
    return row


def cleanups(root):
    root.mkdir()
    runs = {}
    for case in ("ordinary", "caught", "double"):
        expected = None
        for mode in ("stock", "device"):
            folder = root / f"{case}-{mode}"
            folder.mkdir()
            rustc = control.RUSTC if mode == "stock" else check.RUSTC
            binary = folder / "probe"
            base = [
                rustc,
                "--edition=2021",
                "-Copt-level=3",
                "-Ccodegen-units=16",
                "-Cembed-bitcode=no",
            ]
            cmd = base + [
                "--crate-type=bin",
                "--crate-name=cleanup",
                "--cfg",
                case,
                HERE / "cleanup.rs",
                "-o",
                binary,
            ]
            env = check.env_for(folder)
            if case == "caught":
                rlib = folder / "libcatcher.rlib"
                check.run(
                    folder, base + ["--crate-type=rlib", HERE / "catcher.rs", "-o", rlib], env=env
                )
                cmd += ["--extern", f"catcher={rlib}"]
            if mode == "device":
                env.update(
                    RUSTC_GPU_PROGRAM="cleanup",
                    RUSTC_GPU_BACKEND=str(check.capture(folder)),
                    GPU_SSA_MASK="31",
                )
                if case == "ordinary":
                    check.run(folder, cmd, env=dict(env, RUSTC_GPU_WHOLE="other", RUSTC_GPU_HIR="1"),
                              reject="requires explicit singly selected release bin")
                    require(not binary.exists() and not (folder/"request").exists(),
                            "mixed HIR program dispatched")
            check.run(folder, cmd, env=env)
            status, out, err = execute(binary, [])
            require(err.count(b"\ninner\nouter\n") == 1 and b"intentional" in err and not out, err)
            if case == "double":
                # A double panic emits a process-specific backtrace.
                require(status == -6 and b"secondary" in err and b"aborting" in err, (status, err))
                err = err.split(b"secondary")[0]
            key = (status, err)
            if expected is None:
                expected = key
            else:
                require(key == expected, (key, expected))
                rec = graph.receipts((folder / "stderr").read_text(), ["cleanup"])["cleanup"]
                require(
                    rec["object"] == graph.fingerprint((folder / "reply").read_bytes()[:-16]),
                    "cleanup object",
                )
                runs[case] = dict(status=status, stderr=err.decode(), receipt=rec)
                if case == "caught":
                    runs[case]["sanitizers"] = replay(
                        folder, (folder / "request").read_bytes(), (folder / "reply").read_bytes()
                    )
    return runs


def host_profile(folder, row, binary=BIN, libraries=(), controls=()):
    crox = control.ROOT / "runs/measureme/target/release/crox"
    subprocess.run([crox, "--dir", folder, "--minimum-duration", "0"], cwd=folder, check=True)
    data = json.loads((folder / "chrome_profiler.json").read_text())
    names = {r["pid"]: r["args"]["name"] for r in data if r["name"] == "process_name"}
    counters = {n: Counter() for n in [LIB, *libraries, binary, *controls]}
    times = {n: Counter() for n in counters}
    intervals = []
    for event in data:
        if event["ph"] != "X" or names[event["pid"]] not in counters:
            continue
        name = names[event["pid"]]
        counters[name][event["name"]] += 1
        times[name][event["name"]] += event["dur"]
        if event["name"] in ("gpu_worker", "gpu_pack"):
            intervals.append((event["ts"], event["ts"] + event["dur"], event["name"]))
    for name, count in counters.items():
        if name in controls:
            require(not count["gpu_worker"] and count["parse_crate"], f"CPU control {name}")
            continue
        require(
            count["gpu_worker"] == 1
            and not count["LLVM_module_codegen_emit_obj"]
            and not count["codegen_unit"],
            f"CPU codegen for {name}",
        )
    frontend = {
        "parse_crate",
        "typeck_root",
        "mir_built",
        "mir_borrowck",
        "optimized_mir",
        "collect_and_partition_mono_items",
    }
    require(
        (LIB in controls or not frontend.intersection(counters[LIB]))
        and counters[LIB]["generate_crate_metadata"]
        and counters[binary]["run_linker"]
        and all(
            counters[n]["gpu_pack"] == 1 and counters[n]["optimized_mir"]
            for n in (*libraries, binary)
        ),
        "wrong compiler boundary",
    )

    # Different rustc processes can overlap. Sum only disjoint spans.
    def covered(pack):
        total = end = 0
        for start, stop, kind in sorted(intervals):
            if pack or kind == "gpu_worker":
                total += max(0, stop - max(start, end))
                end = max(end, stop)
        return total

    worker, pipeline = covered(False), covered(True)
    wall = row["wall_ns"] / 1000
    return dict(
        worker_us=worker,
        pipeline_us=pipeline,
        inclusive_us=times,
        counts=counters,
        worker_ceiling=wall / (wall - worker),
        pack_and_worker_ceiling=wall / (wall - pipeline),
    )


def diagnostics(root, work, owners):
    root.mkdir()
    stock = build(root / "stock", work, "stock")
    binary = root / "stock/target/release" / BIN
    diagnostics = dict(stock=stock, disabled=build(root / "disabled", work, "disabled"))
    for mode in ("host", "nsys", "flat", "off"):
        mask = 0 if mode == "off" else 31
        folder = root / mode
        folder.mkdir()
        with Service(
            folder / "daemon",
            warm=True,
            trace=mode == "nsys",
            executable=FLAT if mode == "flat" else check.WORKER,
        ) as s:
            row = build(folder, work, mode, owners[mask], s, mask=mask, profile=mode == "host")
        if mode == "host":
            row["host"] = host_profile(folder, row)
        if mode == "nsys":
            row["activity"] = tracing.inspect(s, row["wall_ns"])
            owner = owners[mask]
            stderr = (folder / "cargo.stderr").read_text()
            row["missing"] = reject(
                lambda: physical(row, stderr, s.rows()[1:], work / SOURCE, mask),
                "missing or duplicate",
            )
            row["substitution"] = reject(lambda: owner.linked(binary), "missing definitions")
            mutant = folder / "wrong"
            (main,) = [name for name in owner.names if name.endswith("4tiny4main")]
            patch(folder / "target/release" / BIN, mutant, main, trap=False)
            rc, out, err = execute(mutant, ARGS)
            require(rc == 0 and not out and not err, "wrong-output mutant did not execute")
            row["wrong"] = reject(lambda: owner.linked(mutant), "substituted instruction")
        row.update(service=s.stats, differential=outputs(folder / "target/release" / BIN, binary))
        diagnostics[mode] = row
    return diagnostics


def type_probe(folder, row, expected, value):
    """The measured consumer converts BIAS to u64, so check the exact type independently."""
    folder.mkdir()
    for ty in ("u32", "u16"):
        source = folder / f"client_{ty}.rs"
        source.write_text(
            f"const B: {ty} = bench_input::BIAS; fn main() {{ assert_eq!(B, {value}); }}"
        )
        binary = folder / f"client_{ty}"
        cmd = [
            check.RUSTC,
            "--edition=2021",
            source,
            "--extern",
            f"bench_input={row['archive']}",
            "-o",
            binary,
        ]
        trial = subprocess.run(cmd, env=check.env_for(folder), capture_output=True, timeout=60)
        if ty == expected:
            require(not trial.returncode and execute(binary, []) == (0, b"", b""), trial.stderr)
        else:
            require(trial.returncode == 1 and b"E0308" in trial.stderr, trial.stderr)
        row[f"client_{ty}"] = trial.returncode


def producer(root):
    root.mkdir()
    runs = {}
    for mode in ("stock", "off", "gpu"):
        folder = root / mode
        folder.mkdir()
        rustc = control.RUSTC if mode == "stock" else check.RUSTC
        env = check.env_for(folder)
        if mode != "stock":
            env.update(
                RUSTC_GPU_PROGRAM="producer",
                RUSTC_GPU_BACKEND=str(check.capture(folder)),
                GPU_SSA_MASK="0" if mode == "off" else "31",
            )
        binary = folder / "probe"
        cmd = [
            rustc,
            "--edition=2021",
            "--crate-type=bin",
            "--crate-name=producer",
            "-Ccodegen-units=16",
            "-Copt-level=3",
            "-Cembed-bitcode=no",
            HERE / "producer.rs",
            "-o",
            binary,
        ]
        check.run(folder, cmd, env=env)
        rows = []
        for x, y in [(10, 5), (0, 0), (2**64 - 2, 3), (2**64 - 1, 4), (2**32 - 1, 2**32)]:
            full = ((x + 1) % 2**64) * y
            expected = f"{full % 2**64} {full >> 64 != 0:d}\n".encode()
            actual = execute(binary, [str(x), str(y)])
            require(actual == (0, expected, b""), (mode, x, y, actual))
            rows.append([x, y, actual[1].decode()])
        runs[mode] = rows
    return runs


def edits(root, owners):
    work, target = graph.workspace(root)
    with Service(root / "daemon", warm=True) as s:
        rows = [build(root / "base", work, "gpu", owners[31], s, target=target)]
        rows.append(build(root / "fresh", work, "gpu", owners[31], s, target=target, dirty=()))
        type_probe(root / "before", rows[0], "u32", 1)
        delta = corpus.edit(work, BIN, "public")
        rows.append(
            build(
                root / "public", work, "gpu", None, s, target=target, width=2, value=10, delta=delta
            )
        )
        require(
            rows[0]["receipts"][0]["interface"] != rows[-1]["receipts"][0]["interface"]
            and rows[0]["receipts"][1]["object"] != rows[-1]["receipts"][1]["object"],
            "stale public metadata or consumer",
        )
        type_probe(root / "after", rows[-1], "u16", 10)
        src = work / SOURCE
        src.write_text("pub const BIAS: u8 = 256;\n")
        p = subprocess.run(
            corpus.build_command(BIN, "release"),
            cwd=work,
            capture_output=True,
            timeout=60,
            env=dict(environment(target), **s.env),
        )
        require(
            p.returncode == 101
            and b"device rejected" in p.stderr
            and b"code=12" in p.stderr
            and b"GPU receipt " not in p.stderr,
            p.stderr,
        )
    require(len(s.rows()) == 5, "unexpected edits or no-op dispatch")
    return dict(rows=rows, requests=s.rows(), bad_status=p.returncode, bad_stderr=p.stderr.decode())


def compare(root, work, owners, cold, *, package=BIN, run=build):
    args, value = corpus.cases()[package]
    root.mkdir()
    modes = ["stock", "cold"] if cold else ["stock", "disabled", "llvm", "gpu", "flat", "off"]
    rounds = []
    with (
        nullcontext() if cold else Service(root / "gpu", warm=True) as gpu,
        nullcontext() if cold else Service(root / "flat", warm=True, executable=FLAT) as flat,
    ):
        for index, order in enumerate(confirmation.orders(random.Random(520023), modes)):
            block = {}
            for mode in order:
                service = {"gpu": gpu, "off": gpu, "flat": flat}.get(mode)
                mask = 0 if mode == "off" else 31
                folder = root / f"{index}-{mode}"
                owner = owners[mask] if service or mode == "cold" else None
                row = run(folder, work, mode, owner, service, mask=mask)
                row["elapsed_ns"] = row.get("cold_ns", row["wall_ns"])
                row["native"] = confirmation.native(
                    folder / "target/release" / package, args, value
                )
                save(folder / "result.json", row)
                block[mode] = row
            if not cold:
                require(
                    block["flat"]["executable"] == block["gpu"]["executable"],
                    "different linked GPU/CPU executables",
                )
            print(index, {k: round(r["elapsed_ns"] / 1e6, 2) for k, r in block.items()}, flush=True)
            rounds.append(block)
    stats = {
        mode: dict(
            build_ms=sampling.summary([b[mode]["elapsed_ns"] / 1e6 for b in rounds[1:]]),
            runtime_ms=sampling.summary(
                [b[mode]["native"]["runtime_ns"] / 1e6 for b in rounds[1:]]
            ),
            speedup=sampling.summary(
                [b["stock"]["elapsed_ns"] / b[mode]["elapsed_ns"] for b in rounds[1:]]
            ),
            quality=sampling.summary(
                [
                    b[mode]["native"]["runtime_ns"] / b["stock"]["native"]["runtime_ns"]
                    for b in rounds[1:]
                ]
            ),
        )
        for mode in modes
    }
    return dict(rounds=rounds, stats=stats, services=[] if cold else [gpu.stats, flat.stats])


def main():
    root = check.begin("source-programs-")
    worker = resident.identity()
    require(control.output(FLAT, "--version") == worker["native"], "stale CPU schedule")
    worker["flat"] = sha(FLAT.read_bytes())
    work, _ = graph.workspace(root / "trial")
    results = dict(
        worker=worker, before=baseline.snapshot(), cargo_home=str(baseline.check_cargo_config(root))
    )
    owners = {}
    for mask in (0, 31):
        owners[mask], audit = captured(root / f"capture-{mask}", work, mask)
        results[f"capture-{mask}"] = audit
        save(root / "results.json", results)
    for name, run in [
        ("producer", producer),
        ("cleanups", cleanups),
        ("edits", lambda path: edits(path, owners)),
        ("diagnostics", lambda path: diagnostics(path, work, owners)),
        ("cold", lambda path: compare(path, work, owners, True)),
        ("warm", lambda path: compare(path, work, owners, False)),
    ]:
        print(name, flush=True)
        results[name] = run(root / name)
        save(root / "results.json", results)
    require(worker == dict(resident.identity(), flat=sha(FLAT.read_bytes())), "worker changed")
    results["after"] = baseline.snapshot()
    save(root / "results.json", results)
    print(root, flush=True)


if __name__ == "__main__":
    main()
