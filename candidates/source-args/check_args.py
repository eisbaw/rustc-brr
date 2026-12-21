"""Frozen pico-args, bench-input and args-cli release graph on GX10."""

from array import array
from collections import Counter
from pathlib import Path
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "source-programs"))
import check_programs as programs
from native_owner import code as machine_code
from check_programs import (
    CLIENT,
    FLAT,
    LIB,
    SOURCE,
    Ownership,
    Service,
    baseline,
    check,
    control,
    corpus,
    execute,
    graph,
    one,
    patch,
    reject,
    require,
    resident,
    save,
    sha,
    tracing,
)

PICO, BIN, PACKAGE = "pico_args", "args_cli", "args-cli"
ARGS, VALUE = corpus.cases()[PACKAGE]
NATIVE = (PICO, BIN)
UNITS = {PICO, LIB, PACKAGE}


def environment(target, backend=CLIENT, mask=31):
    env = graph.env(target, "disabled")
    env.update(
        RUSTC_GPU_WHOLE=PICO,
        RUSTC_GPU_WIDE=PICO,
        RUSTC_GPU_UNWIND=PICO,
        RUSTC_GPU_INSTANCES="1",
        RUSTC_GPU_PROGRAM=BIN,
        RUSTC_GPU_BACKEND=str(backend),
    )
    if backend != "llvm":
        env.update(RUSTC_GPU_SOURCE_RLIB=LIB, RUSTC_GPU_SOURCE_CONSTANT=LIB, GPU_SSA_MASK=str(mask))
    return env


def recorder(folder, library=PICO, binary=BIN):
    """Distinguish diagnostic files by request type and entry. Always run the real worker."""
    folder.mkdir()
    for name in ("SRC5", library, binary):
        (folder / name).mkdir()
        check.capture(folder / name)
    wrapper = folder / "record"
    wrapper.write_text(f"""#!{sys.executable}
from array import array
from pathlib import Path
import sys, subprocess
data = sys.stdin.buffer.read()
if data[:4] == b'SRC5':
    name = 'SRC5'
elif data[:4] == b'GPU7':
    w = array('I', data)
    names = [data[4*w[i+1]:4*w[i+1]+w[i+2]-1] for i in range(6,6+12*w[2],12) if w[i]==1]
    name = '{binary}' if b'main' in names else '{library}'
else:
    raise ValueError(data[:4])
subprocess.run([Path(__file__).parent / name / 'record'], input=data, check=True)
""")
    wrapper.chmod(0o755)
    return wrapper


def inventory(root, work, mask):
    """The matched LLVM inventory and pristine mono list are independent of device packing."""
    objects = {name: set() for name in NATIVE}
    monos = {}
    wrapper = recorder(root / "device")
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
        check.run(out, corpus.build_command(PACKAGE, "release")[:-1], env=env, cwd=work)
        rows = [s for s in (out / "stdout").read_text().splitlines() if s.startswith("MONO_ITEM ")]
        monos[mode] = {}
        for name in NATIVE:
            monos[mode][name] = sorted(s for s in rows if f" @@ {name}." in s)
            if mode == "llvm":
                for obj in (target / "release/deps").glob(f"{name}*.o"):
                    objects[name].update(graph.text_symbols(obj))
        require(sum(map(len, monos[mode].values())) == len(rows), "unclassified mono items")
    require(monos["llvm"] == monos["device"], "different matched LLVM mono placements")
    # The matched policy externalizes seven pico_args helpers. One was
    # originally instantiated in the caller, the others were inline-only.
    conversion = "Keys as std::convert::From<[&'static str; 2]>>::from"
    extra = [
        "Arguments::finish",
        "Arguments::from_vec",
        "Keys::first",
        "Keys::second",
        "os_to_str",
        "<Keys as std::convert::From<&'static str>>::from",
    ]

    def item_counts(mode):
        return {
            name: Counter(s.split(" @@ ")[0] for s in rows) for name, rows in monos[mode].items()
        }

    pristine, counts = item_counts("stock"), item_counts("device")
    pristine[PICO].update("MONO_ITEM fn " + fn for fn in [*extra, "<" + conversion])
    counts[BIN].update(["MONO_ITEM fn <pico_args::" + conversion])
    require(pristine == counts, "unexpected changes from pristine mono inventory")
    return objects, monos["device"]


def captured(root, work, mask):
    root.mkdir()
    objects, monos = inventory(root, work, mask)
    folder = root / "device"
    release = folder / "target/release"
    binary = release / PACKAGE
    stderr = (folder / "stderr").read_text()
    _, _, data, interface = programs.constant(stderr, work / SOURCE, 4, 1)
    require(
        data == (folder / "SRC5/request").read_bytes()
        and interface == (folder / "SRC5/reply").read_bytes()[:-16],
        "constant reply",
    )
    native = graph.receipts(stderr, NATIVE)
    owners, audit = {}, {}
    for name, rec in native.items():
        directory = folder / name
        request = (directory / "request").read_bytes()
        (obj,) = (release / "deps").glob(f"{name}*.resident_gpu*.o")
        require(
            obj.read_bytes() == (directory / "reply").read_bytes()[:-16]
            and rec["request"] == graph.fingerprint(request),
            "native reply",
        )
        fns = (
            ("8from_env", "6finish")
            if name == PICO
            else ("22opt_value_from_fn_impl", "16opt_free_from_fn")
        )
        probes = [
            graph.unique_root(
                objects[name], graph.text_symbols(binary), "9pico_args", f"9Arguments{fn}"
            )
            for fn in fns
        ]
        if name == PICO:
            (archive,) = (release / "deps").glob("libpico_args-*.rlib")
            require(graph.member(archive) == obj.read_bytes(), "substituted archive")
        owner = owners[name] = Ownership(obj, probes[0] if name == PICO else "main")
        owner.request = rec["request"]
        owner.counters = resident.verified_counter(one((directory / "metrics").read_text(), "ssa"), rec)
        require(rec["object"] == owner.obj, "wrong object")
        item = owner.audit(
            directory,
            obj,
            binary,
            request,
            objects[name],
            len(monos[name]),
            crate=BIN,
            args=ARGS,
            probes=probes,
        )
        item.update(mono=monos[name], receipt=rec, counters=owner.counters)
        audit[name] = item
    if mask:
        for name in ("SRC5", *NATIVE):
            directory = folder / name
            audit.setdefault(name, {})["sanitizers"] = programs.replay(
                directory, (directory / "request").read_bytes(), (directory / "reply").read_bytes()
            )
    return owners, audit


def reject_slots(folder, request):
    """The instruction and method table must agree on valid slot bounds."""
    words = array("I", request)
    instructions = [
        words[f + 4] + 20 * i
        for f in range(6, 6 + 12 * words[2], 12)
        if words[f] == 1
        for i in range(words[f + 5])
    ]
    require({47, 48, 49} <= {words[i] for i in instructions}, "memory or saturating op missing")
    (slot,) = [
        i + 11
        for i in instructions
        if words[i] == 41 and words[i + 4] == 0xFFFFFFFF and words[i + 11] == 32
    ]
    results = {}
    for value in (2, 4096):
        words[slot] = value
        trial = subprocess.run(
            [check.WORKER],
            input=words.tobytes(),
            env=check.env_for(folder),
            capture_output=True,
            timeout=60,
        )
        require(
            trial.returncode > 0 and not trial.stdout and b"indirect call type" in trial.stderr,
            (value, trial.returncode, trial.stderr),
        )
        results[value] = trial.returncode
    words[slot] = 32
    first = words[slot - 1]
    words[first + 3] ^= 8  # field.offset, then receiver tag, local, byte offset
    trial = subprocess.run([check.WORKER], input=words.tobytes(), env=check.env_for(folder),
                           capture_output=True, timeout=60)
    require(trial.returncode > 0 and not trial.stdout and b"virtual receiver ABI" in trial.stderr,
            ("mismatched receiver", trial.returncode, trial.stderr))
    results["receiver"] = trial.returncode
    return results


def caller(root, capture):
    """External consumer of each archive. Check panic and an indirect call at slot 32."""
    root.mkdir()
    status = {}
    for mode in ("stock", "device"):
        folder = root / mode
        folder.mkdir()
        (archive,) = (capture / mode / "target/release/deps").glob("libpico_args-*.rlib")
        binary = folder / "caller"
        rustc = control.RUSTC if mode == "stock" else check.RUSTC
        env = check.env_for(folder)
        if mode == "device":
            env.update(
                RUSTC_GPU_PROGRAM="caller",
                RUSTC_GPU_BACKEND=str(check.capture(folder)),
                GPU_SSA_MASK="31",
            )
        check.run(
            folder,
            [
                rustc,
                "--crate-type=bin",
                "--crate-name=caller",
                "--edition=2021",
                "-Copt-level=3",
                "-Ccodegen-units=16",
                "-Cembed-bitcode=no",
                "--extern",
                f"pico_args={archive}",
                HERE / "caller.rs",
                "-o",
                binary,
            ],
            env=env,
        )
        rows = []
        for args, expected in [
            (["-n", "17"], b"22\n"),
            (["--count", str(2**64 - 1)], b"18446744073709551615\n"),
            (["-n", "oops"], b""),
            ([], b""),
        ]:
            code, out, err = execute(binary, args)
            require(
                code == (0 if expected else 101)
                and out == expected
                and err.count(b"caller guard\n") == 1,
                (code, out, err),
            )
            rows.append(dict(args=args, status=code, out=out.decode(), err=err.decode()))
        status[mode] = rows
    require(status["stock"] == status["device"], "caller differs")
    rec = graph.receipts((folder / "stderr").read_text(), ["caller"])["caller"]
    reply = (folder / "reply").read_bytes()
    require(rec["object"] == graph.fingerprint(reply[:-16]), "caller object")
    require(
        struct.pack("<II", 0xF94001CE | (32 << 10), 0xD63F01C0) in reply[:-16],
        "slot 32 method did not lower to ldr/blr",
    )
    request = (folder / "request").read_bytes()
    require(rec["request"] == graph.fingerprint(request), "caller request")
    return dict(
        rows=rows,
        receipt=rec,
        invalid=reject_slots(folder, request),
        sanitizers=programs.replay(folder, request, reply),
    )


def physical(row, stderr, requests, source, mask, dirty, width, value, native=NATIVE):
    """Match by request because the independent libraries may submit in either order."""
    require(len(requests) == len(dirty), "missing or duplicate dispatch")
    if not requests:
        return {}
    records = graph.receipts(stderr, native)
    if LIB in dirty:
        records[LIB], row["source"], data, interface = programs.constant(
            stderr, source, width, value
        )
    receipts = {}
    for name in dirty:
        crate = BIN if name == PACKAGE else name
        rec = records[crate]
        (event,) = [r for r in requests if r["request"] == rec["request"]]
        receipts[crate] = event
        if name == LIB:
            magic, size, key = b"SRC5", "metadata", "interface"
            require(
                "elf" not in event
                and "object" not in event
                and event[size] == len(interface)
                and event["upload"] == len(data),
                "wrong constant reply",
            )
        else:
            magic, size, key = b"GPU7", "elf", "object"
        require(
            bytes.fromhex(event["magic"])[::-1] == magic
            and event[key] == rec[key]
            and event["flags"] == (mask << 3 if mask else 256)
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
    require(len({r["nonce"] for r in receipts.values()}) == len(dirty), "repeated dispatch")
    row["program"] = one(stderr, "program")
    row["mir"] = [resident.fields(s[4:]) for s in stderr.splitlines() if s.startswith("GPU wide ")]
    return receipts


def build(
    folder,
    work,
    mode,
    owners=None,
    service=None,
    *,
    target=None,
    mask=31,
    profile=False,
    dirty=UNITS,
    width=4,
    value=1,
    delta=0,
):
    target = target or folder / "target"
    row, units, stderr, service, requests = programs.timed_build(
        folder, work, mode, service, target, mask, profile, dirty, PACKAGE, environment
    )
    by_name = {u["target"]["name"]: u for u in units}
    require(
        len(units) == len(UNITS)
        and by_name.keys() == UNITS
        and {n for n, u in by_name.items() if not u["fresh"]} == dirty,
        units,
    )
    binary = target / "release" / PACKAGE
    if service:
        events = row["receipts"] = physical(
            row, stderr, requests, work / SOURCE, mask, dirty, width, value
        )
        archives = {}
        for name in (LIB, PICO):
            (archives[name],) = [Path(p) for p in by_name[name]["filenames"] if p.endswith(".rlib")]
        row["archive"] = str(archives[LIB])
        require(
            check.members(archives[LIB]) == ["lib.rmeta", "lib.rmeta-link"],
            "unexpected native member",
        )
        archive = graph.member(archives[PICO])
        if PICO in events:
            require(graph.fingerprint(archive) == events[PICO]["object"], "substituted archive")
        if owners:
            require(graph.fingerprint(archive) == owners[PICO].obj, "changed pico-args")
            for name, owner in owners.items():
                owner.linked(binary)
                if name in events:
                    require(
                        events[name]["object"] == owner.obj
                        and events[name]["request"] == owner.request,
                        f"native receipt changed for {name}",
                    )
            if dirty == UNITS:
                # The executable depends on both libraries. Its request is always last.
                stats = [
                    resident.fields(line[4:])
                    for line in (service.path / "stderr").read_text().splitlines()
                    if line.startswith(("CPU ssa ", "GPU ssa "))
                ]
                row["ssa"] = [resident.verified_counter(r, events[name])
                              for name, r in zip(NATIVE, stats[-2:], strict=True)]
                for name, counters in zip(NATIVE, row["ssa"], strict=True):
                    require(
                        counters == owners[name].counters, f"optimizer schedule differs for {name}"
                    )
    else:
        require("GPU " not in stderr, "CPU dispatched")
    corpus.check_output(binary, ARGS, VALUE + delta)
    row.update(executable=sha(binary.read_bytes()), bytes=binary.stat().st_size)
    return row


def edits(root, owners):
    work, target = graph.workspace(root)
    with Service(root / "daemon", warm=True) as s:
        rows = [build(root / "base", work, "gpu", owners, s, target=target)]
        rows.append(build(root / "fresh", work, "gpu", owners, s, target=target, dirty=set()))
        programs.type_probe(root / "before", rows[0], "u32", 1)
        delta = corpus.edit(work, PACKAGE, "public")
        rows.append(
            build(
                root / "public",
                work,
                "gpu",
                None,
                s,
                target=target,
                dirty={LIB, PACKAGE},
                width=2,
                value=10,
                delta=delta,
            )
        )
        programs.type_probe(root / "after", rows[-1], "u16", 10)
        before, after = rows[0]["receipts"], rows[-1]["receipts"]
        require(
            before[LIB]["interface"] != after[LIB]["interface"]
            and before[BIN]["object"] != after[BIN]["object"],
            "stale public metadata or consumer",
        )
    require(len(s.rows()) == 5, "extra request during edit")
    return dict(rows=rows, service=s.stats)


CASES = [
    ARGS,
    ["-n", "4", "α"],
    ["hello", "--count", "15"],
    ["-n", "0", ""],
    ["--count", str(2**64 - 1), "ab"],
    ["-n", "+12", "x"],
    ["--count", "0002", "-"],
    [],
    ["-n"],
    ["--count", "2"],
    ["-n", "-1", "x"],
    ["--count", str(2**64), "x"],
    ["-n", "3", "x", "y"],
    ["-n", "2", "x", "--count", "1"],
    ["--count=3", "z"],
    ["x"],
]


def substitute(owner, binary, cpu, mutant):
    """Replace one required function with the matching LLVM implementation."""
    (symbol,) = [s for s in owner.names if s.endswith("9Arguments6finish")]
    _, body = machine_code(cpu, {symbol})[symbol]
    # This leaf currently consists of two loads, two stores and a RET.
    # Refuse to transplant any different code or PC-relative instructions.
    words = struct.unpack("<5I", body)
    require(
        words == (0x3DC00000, 0xF9400809, 0x3D800100, 0xF9000909, 0xD65F03C0)
        and len(body) <= len(owner.functions[symbol][1]),
        "unexpected CPU finish",
    )
    offset = patch(binary, mutant, symbol, trap=False)
    with mutant.open("r+b") as f:
        f.seek(offset)
        f.write(body)
    corpus.check_output(mutant, ARGS, VALUE)
    return reject(lambda: owner.linked(mutant), "substituted instruction")


def diagnostics(root, work, owners):
    root.mkdir()
    diagnostics = {mode: build(root / mode, work, mode) for mode in ("stock", "disabled", "llvm")}
    stock = root / "stock/target/release" / PACKAGE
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
            row["host"] = programs.host_profile(folder, row, BIN, (PICO,))
        binary = folder / "target/release" / PACKAGE
        if mode == "nsys":
            row["activity"] = tracing.inspect(s, row["wall_ns"])
            stderr = (folder / "cargo.stderr").read_text()
            row["missing"] = reject(
                lambda: physical(row, stderr, s.rows()[1:], work / SOURCE, mask, UNITS, 4, 1),
                "missing or duplicate",
            )
            row["cpu"] = {}
            cpu = root / "llvm/target/release" / PACKAGE
            for name, owner in owners[mask].items():
                row["cpu"][name] = reject(lambda: owner.linked(cpu), "missing")
            row["substitution"] = substitute(
                owners[mask][PICO], binary, cpu, folder / "substituted"
            )
            mutant = folder / "wrong"
            owner = owners[mask][BIN]
            (main,) = [s for s in owner.names if s.endswith("8args_cli4main")]
            patch(binary, mutant, main, trap=False)
            rc, out, err = execute(mutant, ARGS)
            require(rc == 0 and not out and not err, "wrong-output mutant did not execute")
            row["wrong"] = reject(lambda: owner.linked(mutant), "substituted instruction")
        row.update(service=s.stats, differential=programs.outputs(binary, stock, CASES))
        diagnostics[mode] = row
    return diagnostics


def main():
    root = check.begin("source-args-")
    worker = resident.identity()
    require(control.output(FLAT, "--version") == worker["native"], "stale CPU schedule")
    worker["flat"] = sha(FLAT.read_bytes())
    work, _ = graph.workspace(root / "trial")
    results = dict(
        worker=worker,
        before=baseline.snapshot(),
        cargo_home=str(baseline.check_cargo_config(root)),
        source=sha(check.unicode_source("pico-args", "0.5.0").read_bytes()),
    )
    owners = {}
    for mask in (0, 31):
        owners[mask], audit = captured(root / f"capture-{mask}", work, mask)
        results[f"capture-{mask}"] = audit
        save(root / "results.json", results)
    for name, run in [
        ("caller", lambda path: caller(path, root / "capture-31")),
        ("edits", lambda path: edits(path, owners[31])),
        ("diagnostics", lambda path: diagnostics(path, work, owners)),
        (
            "cold",
            lambda path: programs.compare(path, work, owners, True, package=PACKAGE, run=build),
        ),
        (
            "warm",
            lambda path: programs.compare(path, work, owners, False, package=PACKAGE, run=build),
        ),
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
