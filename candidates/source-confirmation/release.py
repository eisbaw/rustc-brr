"""One native ownership policy from clean Cargo to edited executable on GX10."""

from contextlib import ExitStack, nullcontext
from pathlib import Path
import json
import os
import random
import subprocess
import sys
import tempfile
import time
import traceback

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "source-itertools"))
import check_itertools as generic
import check_programs as tiny
import check_args as args
import source_graph as source
import compare_flat as flat
from confirm import (
    save,
    check,
    require,
    corpus,
    baseline,
    graph,
    Service,
    CLIENT,
    SEED,
    confirmation,
    stats,
)
from source_graph import sha, member
import tracing

PROGRAMS = {"tiny": tiny, "args-cli": args, "generic": generic}


def environment(name, target, mode, mask):
    if mode in ("stock", "disabled"):
        return graph.env(target, mode)
    worker = mode in flat.WORKERS
    require(worker or mode == "llvm", mode)
    if name == source.FROZEN:
        env = source.environment(name, target, "gpu" if worker else "llvm")
        if worker:
            env.update(GPU_SSA_MASK=str(mask))
        return env
    return PROGRAMS[name].environment(target, CLIENT if worker else "llvm", mask)


def artifact(unit):
    """Normalize working directory names, preserving full package, target and profile."""
    package = unit["package_id"]
    if package.startswith("path+file:"):
        package = package.rsplit("/", 1)[1]
    return (
        package,
        unit["target"]["name"],
        tuple(unit["target"]["kind"]),
        tuple(unit["features"]),
        json.dumps(unit["profile"], sort_keys=True),
    )


def require_unique(symbols, roots):
    for root in roots:
        copies = [s for s in symbols if s == root or s.startswith(root + ".")]
        require(copies == [root], f"absent or duplicate entry {copies}")


def ownership(name, binary, records, owners, changed):
    symbols = graph.text_symbols(binary)
    for crate, owner in owners.items():
        is_program = owner.anchor == "main"
        roots = [owner.anchor]
        if is_program:
            roots.append(next(s for s in owner.names if s.endswith(f"{len(crate)}{crate}4main")))
        require_unique(symbols, roots)
        if is_program and changed:
            # The edited object is checked against a new clean capture below.
            continue
        owner.linked(binary)
        if crate in records:
            rec = records[crate]
            require(
                rec["request"] == owner.request and rec["object"] == owner.obj,
                f"unexpected native reply for {crate}",
            )
    if name == source.FROZEN:
        compiler_roots(symbols)


def compiler_roots(symbols):
    for lib, fns in graph.WITNESSES.items():
        for fn in fns:
            matches = [s for s in symbols if fn in s and (lib in s or s.startswith("g32"))]
            require(len(matches) == 1, f"absent or duplicate entry {fn} {matches}")


def program_events(name, row, work, binary, units, stderr, requested, dirty, mask, delta):
    native = tuple(n for n in requested if n != tiny.LIB)
    events = args.physical(
        row,
        stderr,
        row["events"],
        work / tiny.SOURCE,
        mask,
        dirty,
        2 if delta == 9 else 4,
        10 if delta == 9 else 1,
        native=native,
    )
    receipts = graph.receipts(stderr, native)
    for lib in requested[:-1]:
        (archive,) = [Path(p) for p in units[lib]["filenames"] if p.endswith(".rlib")]
        if lib == tiny.LIB:
            require(
                check.members(archive) == ["lib.rmeta", "lib.rmeta-link"],
                "unexpected native member",
            )
            row["archive"] = str(archive)
        else:
            data = member(archive)
            require(graph.fingerprint(data) == receipts[lib]["object"], "substituted archive")
            row["objects"][lib] = sha(data)
    if tiny.LIB in requested:
        # Cargo can replay prior stderr even when no request was made.
        info, _, _, _ = tiny.constant(
            stderr, work / tiny.SOURCE, 2 if delta == 9 else 4, 10 if delta == 9 else 1
        )
        row["interface"] = info["interface"]
    return events


def mutations(row, index, stderr, work, binary, name, selected, mask):
    bad = {}
    if name == source.FROZEN:
        records = source.receipts(stderr, selected)

        def verify(requests):
            source.physical(row, requests, stderr, records, selected, mask)
    else:

        def verify(requests):
            program_events(
                name,
                dict(row, events=requests),
                work,
                binary,
                index,
                stderr,
                selected,
                selected,
                mask,
                0,
            )

    events = row["events"]
    bad["drop"] = tiny.reject(
        lambda: verify(events[1:]),
        "physical request count" if name == source.FROZEN else "missing or duplicate dispatch",
    )
    replay = [dict(events[0], nonce=events[1]["nonce"]), *events[1:]]
    bad["replay"] = tiny.reject(
        lambda: verify(replay), "wrong nonce" if name == source.FROZEN else "GPU resident nonce"
    )
    symbols = graph.text_symbols(binary)
    if name == source.FROZEN:
        (root,) = [s for s in symbols if "rustc_lexer" in s and "first_token" in s]
        bad["duplicate"] = tiny.reject(
            lambda: compiler_roots(symbols + [root + ".llvm.123"]), "absent or duplicate"
        )
    else:
        bad["duplicate"] = tiny.reject(
            lambda: require_unique(symbols + ["main.llvm.123"], ["main"]), "absent or duplicate"
        )
    if tiny.LIB in selected:
        bad["stale"] = tiny.reject(
            lambda: tiny.constant(stderr, work / tiny.SOURCE, 2, 10), "wrong constant provenance"
        )
    return bad


def ordinary_links(row, name, mode, binary, index, owners):
    """Report surviving native definitions in ordinary builds without inventory flags."""
    symbols = graph.text_symbols(binary)
    if mode == "llvm":
        require_unique(symbols, ["main"])
        program = name.replace("-", "_")
        require(
            sum(s.endswith(f"{len(program)}{program}4main") for s in symbols) == 1,
            "missing ordinary Rust main",
        )
    for crate, owner in owners.items():
        seen = dict(linked=sorted(owner.names.intersection(symbols)), total=len(owner.names))
        if owner.anchor != "main":
            (archive,) = [Path(p) for p in index[crate]["filenames"] if p.endswith(".rlib")]
            definitions = graph.text_symbols(archive)
            seen.update(archive=sorted(owner.names.intersection(definitions)))
            if mode == "llvm":
                roots = {
                    "pico_args": ["9Arguments8from_env", "9Arguments6finish"],
                    "itertools": ["16checked_binomial"],
                }[crate]
                seen["required"] = [
                    graph.unique_root(definitions, symbols, crate, fn) for fn in roots
                ]
        row.setdefault("ordinary", {})[crate] = seen


def verify(
    row,
    folder,
    work,
    target,
    name,
    mode,
    selected,
    mask,
    owners,
    *,
    rebuilt=None,
    delta=0,
    probe=False,
):
    units = [
        m
        for m in map(json.loads, (folder / "cargo.jsonl").read_text().splitlines())
        if m["reason"] == "compiler-artifact"
    ]
    dirty = {u["target"]["name"] for u in units if not u["fresh"]}
    expected = {u["target"]["name"] for u in units} if rebuilt is None else rebuilt
    require(
        dirty == expected and (rebuilt is not None or not any(u["fresh"] for u in units)),
        f"wrong rebuilt units {dirty}, expected {expected}",
    )
    index = {u["target"]["name"].replace("-", "_"): u for u in units}
    key = name.replace("-", "_")
    require(key in index and set(selected) <= index.keys(), "missing selected artifact")
    if selected:
        require(len(index) == len(units), "duplicate artifact")
        for crate in selected:
            unit = index[crate]
            require(
                unit["profile"]["opt_level"] == "3"
                and unit["target"]["kind"] == (["bin"] if crate == key else ["lib"]),
                crate,
            )
    row["units"] = sorted(artifact(u) for u in units)
    stderr = (folder / "cargo.stderr").read_text()
    require("jobserver" not in stderr, "jobserver")
    binary = target / "release" / name
    row.update(rebuilt=sorted(dirty), binary=sha(binary.read_bytes()), objects={})
    worker = mode in flat.WORKERS
    expected_events = [c for c in selected if not index[c]["fresh"]] if worker else []
    require(len(row["events"]) == len(expected_events), "unexpected physical requests")
    if not worker:
        require("GPU " not in stderr, "CPU dispatched")
        if owners:
            ordinary_links(row, name, mode, binary, index, owners)
    if name == source.FROZEN:
        source.inspect(
            row,
            folder,
            target,
            name,
            "gpu" if worker else mode,
            delta,
            rebuilt=dirty,
            requests=row["events"],
            mask=mask,
            probes=probe,
        )
    elif worker:
        row["physical"] = program_events(
            name, row, work, binary, index, stderr, selected, expected_events, mask, delta
        )
    if worker:
        ownership(name, binary, row["physical"], owners, delta != 0)
        if probe:
            row["mutations"] = mutations(row, index, stderr, work, binary, name, selected, mask)
    row["metadata_only"] = sum("elf" not in e for e in row["events"])
    row["gpu_calls"] = len(expected_events) if mode == "gpu" else 0
    arguments, value = corpus.cases()[name]
    corpus.check_output(binary, arguments, value + delta)


def build(
    folder,
    work,
    target,
    name,
    mode,
    selected,
    mask,
    owners,
    shared=None,
    *,
    rebuilt=None,
    delta=0,
    probe=False,
    profile=False,
    timed=False,
    preparation=None,
    lld=None,
):
    folder.mkdir()
    worker = mode in flat.WORKERS
    env = environment(name, target, mode, mask)
    if preparation:
        require(set(preparation) <= {"RUSTC_GPU_FRONTEND", "RUSTC_GPU_RANK"},
                "unsupported preparation override")
        env.update(preparation)
    if lld:
        require(not profile and not env["RUSTFLAGS"], "LLD requires uninstrumented builds")
        env["RUSTFLAGS"] = f"-Clink-arg=-B{lld.parent} -Clink-arg=-fuse-ld=lld"
    if profile:
        env["RUSTFLAGS"] = f"-Zself-profile={folder}"
    command = corpus.build_command(name, "release")
    cold = worker and shared is None
    scope = (
        Service(folder / "daemon", executable=flat.WORKERS[mode]) if cold else nullcontext(shared)
    )
    with scope as service:
        if service:
            flat.verify_service(service, mode)
            offset = len(service.rows())
            previous = len((service.path / "stderr").read_text())
            env.update(service.env)
        start = time.monotonic_ns() // 1000
        row = baseline.invoke(command, work, env, folder / "cargo")
        row.update(start_us=start, end_us=time.monotonic_ns() // 1000)
    row.update(
        cargo_ns=row["wall_ns"],
        events=[],
        settings={
            k: v for k, v in env.items() if k.startswith(("GPU_", "RUSTC")) or k == "RUSTFLAGS"
        },
    )
    if cold:
        row.update(service=service.stats, wall_ns=service.stats["elapsed_ns"])
    if worker:
        expected = (
            set(selected)
            if rebuilt is None
            else set(selected) & {x.replace("-", "_") for x in rebuilt}
        )
        row["events"] = service.completed(offset + len(expected))[offset:]
        row["counts"] = flat.counters(
            (service.path / "stderr").read_text()[previous:], mode, row["events"]
        )
        require(
            len(row["counts"]) == len(expected - {tiny.LIB})
            and all(dict(c)["mask"] == mask for c in row["counts"]),
            "optimizer pass counts",
        )
        row["worker"] = service.digest
    verify(
        row,
        folder,
        work,
        target,
        name,
        mode,
        selected,
        mask,
        owners,
        rebuilt=rebuilt,
        delta=delta,
        probe=probe,
    )
    if timed:
        row.update(confirmation.native(target / "release" / name, *corpus.cases()[name]))
    return row


def capture_edit(folder, work, name, mask):
    """The executable's request and linked code must match a fresh edited capture."""
    library, binary = {
        "tiny": ("unused", "tiny"),
        "args-cli": args.NATIVE,
        "generic": generic.NATIVE,
    }[name]
    record = args.recorder(folder, library, binary)
    target = folder / "target"
    env = PROGRAMS[name].environment(target, record, mask)
    baseline.invoke(corpus.build_command(name, "release"), work, env, folder / "capture")
    data = (folder / binary / "reply").read_bytes()[:-16]
    obj = folder / "edited.o"
    obj.write_bytes(data)
    owner = tiny.Ownership(obj)
    owner.request = graph.fingerprint((folder / binary / "request").read_bytes())
    owner.linked(target / "release" / name)
    return owner


def edits(root, name, selected, mask, owners, scenario):
    work, target = graph.workspace(root)
    with Service(root / "daemon", warm=True) as server:

        def run(label, *, dest=target, rebuilt=None, delta=0):
            return build(
                root / label,
                work,
                dest,
                name,
                "gpu",
                selected,
                mask,
                owners,
                server,
                rebuilt=rebuilt,
                delta=delta,
            )

        base = run("prime")
        noop = run("noop", rebuilt=set())
        delta = corpus.edit(work, name, scenario)
        dirty = {name, "bench_input"} if scenario == "public" else {name}
        edit = run("edited", rebuilt=dirty, delta=delta)
        clean = run("clean", dest=root / "reference", delta=delta)
        require(
            base["binary"] == noop["binary"] != edit["binary"] == clean["binary"],
            f"stale, spurious or incorrect {scenario} rebuild",
        )
        require(edit["objects"] == clean["objects"], "edited archives")
    require(
        server.rows() == base["events"] + edit["events"] + clean["events"], "edit receipt mismatch"
    )
    if name in PROGRAMS:
        owner = capture_edit(root / "capture", work, name, mask)
        owner.linked(target / "release" / name)
        crate = name.replace("-", "_")
        for r in edit, clean:
            require(
                r["physical"][crate]["request"] == owner.request
                and r["physical"][crate]["object"] == owner.obj,
                "stale edited program",
            )
        if tiny.LIB in selected:
            require(
                edit["interface"] == clean["interface"]
                and (base["interface"] != edit["interface"]) == (scenario == "public"),
                "interface",
            )
            if scenario == "public":
                tiny.type_probe(root / "client", edit, "u16", 10)
    stock = build(
        root / "stock",
        work,
        root / "reference-stock",
        name,
        "stock",
        selected,
        mask,
        {},
        delta=delta,
    )
    return dict(base=base, noop=noop, edit=edit, clean=clean, stock=stock)


def reject_dev(root, name, mask):
    work, target = graph.workspace(root)
    dev = subprocess.run(
        corpus.build_command(name, "dev"),
        capture_output=True,
        timeout=120,
        cwd=work,
        env=environment(name, target, "gpu", mask),
    )
    output = dev.stdout + dev.stderr
    (root / "dev.log").write_bytes(output)
    expected = [
        b"no overflow checks, debug info, incremental",
        b"requires native AArch64 GNU/Linux release rlib",
    ]
    require(
        dev.returncode == 101
        and any(x in output for x in expected)
        and b"GPU resident nonce=" not in output
        and not (target / "debug" / name).exists(),
        f"unexpected dev result {root}",
    )
    return dict(status=dev.returncode, diagnostic=[x.decode() for x in expected if x in output])


def validate(root, name, selected, mask):
    root.mkdir()
    print("diagnostics", name, flush=True)
    evidence = dict(rejected_dev=reject_dev(root / "dev", name, mask))
    work, _ = graph.workspace(root / "source")
    owners = {}
    if name in PROGRAMS:
        owners, audit = PROGRAMS[name].captured(root / "inventory", work, mask)
        if name == "tiny":
            owners = {"tiny": owners}
        save(root / "inventory.json", audit)
    for phase in ("device", "host"):
        with Service(root / (phase + "-server"), warm=True, trace=phase == "device") as s:
            row = build(
                root / phase,
                work,
                root / phase / "target",
                name,
                "gpu",
                selected,
                mask,
                owners,
                s,
                profile=phase == "host",
                probe=phase == "device",
            )
        require(s.rows() == row["events"], "diagnostic service count")
        row["service"] = s.stats
        if phase == "device":
            row["activity"] = tracing.inspect(s, row["wall_ns"])
            print(name, "kernel fraction", row["activity"]["fraction"], flush=True)
        elif name == source.FROZEN:
            row["host"] = flat.measure_source.metadata(root / phase, name)
        else:
            libraries, controls = {
                "tiny": ((), ()),
                "args-cli": ((args.PICO,), ()),
                "generic": ((generic.LIBRARY,), generic.CONTROLS),
            }[name]
            row["host"] = tiny.host_profile(
                root / phase, row, name.replace("-", "_"), libraries, controls
            )
        evidence[phase] = row
        save(root / "verified.json", evidence)
    for scenario in ("leaf", "public"):
        evidence[scenario] = edits(root / scenario, name, selected, mask, owners, scenario)
        save(root / "verified.json", evidence)
    return owners


def sample(root, phase, name, selected, mask, owners, rng, log):
    """Cold services end immediately after Cargo. Persistent trials use independent controls."""
    rounds = []
    modes = ["stock", "disabled"] + (["llvm", *flat.WORKERS] if selected else [])
    shared = {}
    with ExitStack() as stack:
        if phase == "warm" and selected:
            for m, worker in flat.WORKERS.items():
                shared[m] = stack.enter_context(
                    Service(root / f"{name}-{m}", warm=True, executable=worker)
                )
        for i, order in enumerate(confirmation.orders(rng, modes)):
            group = {}
            for mode in order:
                path = root / f"{name}-{i}-{mode}"
                path.mkdir()
                row = dict(
                    name=name, mode=mode, iteration=i, folder=path.name, load=os.getloadavg()
                )
                try:
                    with tempfile.TemporaryDirectory(dir=path) as tmp:
                        work, target = graph.workspace(Path(tmp) / "source")
                        row.update(
                            build(
                                path / "build",
                                work,
                                target,
                                name,
                                mode,
                                selected,
                                mask,
                                owners,
                                shared.get(mode),
                                timed=True,
                                probe=i == 0,
                            )
                        )
                    ref = group or (rounds and rounds[0])
                    if ref:
                        require(
                            row["units"] == next(iter(ref.values()))["units"], "changed Cargo units"
                        )
                    group[mode] = row
                    if flat.WORKERS.keys() <= group.keys():
                        flat.parity(group)
                        require(
                            group["cpu"].get("interface") == group["gpu"].get("interface"),
                            "CPU/GPU metadata mismatch",
                        )
                        for n in group["cpu"]["physical"]:
                            a, b = (group[m]["physical"][n] for m in flat.WORKERS)
                            require(a.get("object") == b.get("object"), f"object mismatch {n}")
                except (Exception, SystemExit):
                    row["failure"] = traceback.format_exc()
                    raise
                finally:
                    print(json.dumps(row), file=log)
            rounds.append(group)
            print(
                phase,
                name,
                i,
                {m: round(v["wall_ns"] / 1e6, 2) for m, v in group.items()},
                flush=True,
            )
    for mode, s in shared.items():
        require(
            s.rows() == [event for g in rounds for event in g[mode]["events"]],
            "persistent service receipt mismatch",
        )
    return rounds


def release(root, selection, mask):
    for name, version in [
        ("unicode-xid", "0.2.6"),
        ("rustc_lexer", "0.1.0"),
        ("pico-args", "0.5.0"),
    ]:
        check.unicode_source(name, version)
    owners = {
        name: validate(root / name, name, chosen, mask) if chosen else {}
        for name, chosen in selection.items()
    }
    results = {}
    for phase in ("cold", "warm"):
        folder = root / phase
        folder.mkdir()
        rng = random.Random(SEED)
        packages = {}
        with (folder / "samples.jsonl").open("x", buffering=1) as log:
            for name, chosen in selection.items():
                rounds = sample(folder, phase, name, chosen, mask, owners[name], rng, log)
                packages[name] = stats.fold(
                    rounds, "gpu" if chosen else "disabled", random.Random(SEED)
                )
        combined = stats.suite(packages, rng)
        results[phase] = dict(
            packages=packages,
            suite=combined,
            build_pass=combined["ci95"][0] >= 2,
            quality_pass=all(p["runtime_ratio"]["ci95"][1] <= 1.05 for p in packages.values()),
        )
        print(phase, combined, flush=True)
        save(root / "results.json", results)
