"""One real Cargo workspace with four native compilation requests in one worker."""

import argparse
from contextlib import ExitStack, contextmanager, nullcontext
import hashlib
import json
from pathlib import Path
import random
import re
import runpy
import shutil
import sqlite3
import struct
from statistics import median
import subprocess
import tempfile
from time import monotonic_ns as clock

from dispatch import BASE, LEX, BIN, XID, BIAS, checksum, load, program, write, selected

p = program()
c = p.control
worker = p.resident
g = worker.graph
require = p.require
link = runpy.run_path(str(BASE / "program-linked/run.py"))
runtime = runpy.run_path(str(BASE / "program-link/run.py"))
HERE = Path(__file__).resolve().parent
UNITS = (XID, BIAS, LEX, BIN)


def prepare(development):
    g.corpus.cases()
    g.check.unicode_source("unicode-xid", "0.2.6")
    lib = g.check.unicode_source("rustc_lexer", "0.1.0")
    if development:
        fork = c.FORK / "build/host/stage1/bin/rustc"
        version = c.worker_sources()
        require(c.output(worker.CLIENT, "--version") == version, "stale client")
        info = dict(
            development=True,
            fork=str(fork),
            backend=dict(native=version, client=p.wrapper.digest(worker.CLIENT)),
        )
    else:
        fork = p.FORK
        info = c.preflight()
        info["candidate"] = c.verified_candidate(fork, info["fork"])
        info["backend"] = worker.identity()
    programs = c.ROOT / "runs/graph-resident"
    info["workers"] = {
        dev: dict(sha256=p.wrapper.digest(programs / dev)) for dev in p.DEVICES
    }
    p.check_workers(programs, info["workers"])
    root = Path(tempfile.mkdtemp(prefix="graph-resident-", dir=programs.parent))
    print(root, flush=True)
    (root / "attempts").mkdir()
    shutil.copytree(g.corpus.SUITE, root / "project")
    write(root / "identity.json", info)
    _, declarations = p.lib["resolved"]["declarations"](root)
    cfg = dict(
        stock=str(c.RUSTC),
        fork=str(fork),
        sysroot=str(c.SYSROOT),
        pin=c.PIN[:9],
        lib=str(lib),
        original_mir=True,
        trailer=declarations["trailer"],
    )
    report = dict(
        development=development,
        configuration=cfg,
        declarations=declarations,
        runtime=link["runtime"](p),
        command=p.cargo.BUILD,
    )
    write(root / "setup.json", report)
    return root, report


def service(root, report, label, dev, trace=False):
    srv = worker.Service(
        root / label,
        slots=2,
        executable=c.ROOT / "runs/graph-resident" / dev,
        warm=True,
        trace=trace,
        experiment_version=c.worker_sources() if report["development"] else None,
    )
    srv.settings.update(
        LPB_ATTEMPTS=str(root / "attempts"), LEXER_LOCKED="1", **report["runtime"]
    )
    srv.pie = True
    return srv


def environment(report, srv, folder, target, policy, pie, graph_id, **control):
    srv.check_identity()
    cfg = report["configuration"]
    client = getattr(srv, "client", worker.CLIENT)
    selectors = dict(
        srv.env,
        RUSTC_GPU_BACKEND=str(client),
        RUSTC_GPU_SOURCE_ABI=cfg["pin"],
        RUSTC_GPU_SOURCE_RLIB="unicode_xid,bench_input",
        RUSTC_GPU_SOURCE_CONSTANT=BIAS,
        RUSTC_GPU_SOURCE_BUNDLE=str(BASE / "source-unicode/slice.tmpl"),
        RUSTC_GPU_REQUIRE_SOURCE_RLIB="1",
        GPU_SSA_MASK="31",
    )
    program_env = p.program_env(client, srv)
    program_env["RUSTC_GPU_PIE"] = str(pie)
    # Cargo compares a single environment to every unit's dep-info.
    # Keep selectors stable, including across worker/socket replacement.
    for key in ("RUSTC_GPU_PROGRAM", "RUSTC_GPU_PIE"):
        selectors[key] = program_env[key]
    for key in ("RUSTC_GPU_SOURCE_RLIB", "RUSTC_GPU_SOURCE_CONSTANT"):
        program_env[key] = selectors[key]
    selected_cfg = dict(
        cfg,
        worker=str(srv.executable),
        policy=policy,
        socket=srv.env["GPU_WHOLE_SOCKET"],
        server=dict(pid=srv.pid, version=srv.version),
        deps=str(target / "release/deps"),
        selectors=selectors,
        program_env=program_env,
        **control,
    )
    if pie == 2:
        require(0 < graph_id < 2**32, "bad graph ID")
        selected_cfg["graph_id"] = graph_id
        for extra in selectors, program_env:
            extra["GPU_GRAPH_ID"] = str(graph_id)
    write(folder / "config.json", selected_cfg)
    env = p.cargo.delivery.build_env(target)
    wrapper = str(HERE / "dispatch.py")
    env.update(
        selectors,
        RUSTC_WRAPPER=wrapper,
        # GPU_WHOLE_SERVER already tracks this same worker for all four units.
        LPB_FORK=cfg["fork"],
        LPB_WRAPPER=wrapper,
        RUSTC_GPU_GRAPH_XID="1",
        GRAPH_ATTEMPT=str(folder),
        RUSTC_GPU_LIBRARY=policy,
        **p.wrapper.export_env(cfg),
    )
    env.update(getattr(srv, "native_env", {}))
    return env


@contextmanager
def subject(srv, pie, graph_id):
    if pie == 1:
        yield
        return
    from graph_control import open_graph, close_graph

    open_graph(srv, graph_id)
    try:
        yield
    finally:
        close_graph(srv, graph_id)


def union_duration(intervals):
    total = last = 0
    for start, end in sorted(intervals):
        require(0 <= start <= end, "invalid interval")
        total += max(0, end - max(start, last))
        last = max(last, end)
    return total


def verify(row, srv, folder, target, base, bias, *, inherit=None):
    inherited = inherit or {}
    new = set(UNITS) - inherited.keys()
    physical = srv.completed(base + len(new - {LEX}))[base:]
    cfg = load(folder / "config.json")
    require(cfg.get("inherit", {}) == inherited, folder)
    units = {
        n: selected(folder, target / "release/deps", n, None, cfg)
        for n in (LEX, BIAS, XID)
    }
    units[BIN] = load(folder / (BIN + ".json"))
    require(all(units[n]["graph_id"] == row["graph_id"] for n in new), folder)
    require(int(units[BIAS]["value"]) == bias, units[BIAS])
    by_name = {}
    for name in XID, BIAS:
        if name in inherited:
            continue
        rec = units[name]
        (hit,) = [r for r in physical if r["nonce"] == rec["nonce"]]
        key = "object" if name == XID else "interface"
        magic = b"SRC4" if name == XID else b"SRC5"
        require(
            hit["request"] == rec["request"]
            and hit[key] == rec["product"]
            and hit["flags"] == 248
            and bytes.fromhex(hit["magic"])[::-1] == magic,
            name,
        )
        by_name[name] = hit
    rec = units[LEX]
    lex_folder = folder.parent / inherited[LEX]["tag"] if LEX in inherited else folder
    (hit,) = [
        worker.fields(x)
        for x in srv.log.read_text().splitlines()
        if x.startswith("library ") and worker.fields(x)["tag"] == lex_folder.name
    ]
    require(
        int(hit["nonce"]) == rec["library_nonce"]
        and hit["status"] == "0"
        and int(hit["typed"]) == int(row["policy"] == "typed")
        and rec["xid"] == units[XID]["metadata"]
        and rec["worker"]["upload_bytes"] == (lex_folder / "input.qin").stat().st_size,
        "LPB1",
    )
    # Both policies carry an QIN checksum in LPB1 outside
    # allocated sections. Compare all remaining bytes across policies and
    # still require complete member equality within each policy.
    member = (lex_folder / "native.o").read_bytes()[: rec["elf_bytes"]]
    record = int.from_bytes(member[40:48], "little") - 4 * (32 + 16 + 74 * 3)
    magic = b"QIN5" if row["policy"] == "typed" else b"QIN4"
    require(
        192 <= record and member[record + 128 : record + 136] == b"LPB1" + magic, folder
    )
    row["lexer_payload"] = hashlib.sha256(
        member[:64]
        + member[192:record]
        + member[record + 128 : record + 132]
        + member[record + 136 :]
    ).hexdigest()
    if LEX in new:
        by_name[LEX] = hit
    log = (folder / "program.err").read_text()
    (inner,) = re.findall(r"^GPU PIE inner request=(\w+)$", log, re.M)
    transfers = re.findall(
        r"^GPU PIE (archive|member) crate=(\w+) checksum=(\w+) path=(.+)$", log, re.M
    )
    resident = row["pie"] == 2
    expected = []
    sizes = {}
    for name in LEX, XID, BIAS:
        path = Path(units[name]["path"])
        sizes[name] = path.stat().st_size
        if "native" in units[BIN]:
            path = folder / "compiler.stage" / path.name
        expected.append(
            (
                "member" if resident else "archive",
                name,
                units[name]["product"] if resident else checksum(path.read_bytes()),
                str(path),
            )
        )
    require(transfers == expected, (transfers, expected))
    if resident:
        held = [
            worker.fields(x)
            for x in srv.log.read_text().splitlines()
            if x.startswith(f"retained graph={row['graph_id']} ")
        ]
        require(len(held) == 3 - len(inherited), held)
        for i, name in enumerate((LEX, XID, BIAS)):
            if name in inherited:
                continue
            size = (
                units[LEX]["elf_bytes"] if name == LEX else by_name[name].get("elf", 0)
            )
            (item,) = [v for v in held if int(v["role"]) == i]
            require(
                item["checksum"] == units[name]["product"]
                and int(item["bytes"]) == size,
                item,
            )
        row["retained"] = held
    require(units[BIN]["imports"] == {n: units[n]["archive"] for n in sizes}, folder)
    (rec,) = [
        worker.fields(x[4:]) for x in log.splitlines() if x.startswith("GPU receipt ")
    ]
    (hit,) = [r for r in physical if r.get("object") == rec["object"]]
    worker.verify([hit], log, [rec], expected_flags=248)
    exe = target / "release/compiler"
    require(
        hit["object"] == checksum(exe.read_bytes())
        and rec["crate"] == BIN
        and hit["magic"] == ("32454950" if resident else "31454950")
        and hit["elf"] == exe.stat().st_size,
        "wrong executable",
    )
    by_name[BIN] = hit
    for name in new:
        a = units[name]
        event = by_name[name]
        require(
            row["start_ns"] <= a["begin_ns"]
            and a["end_ns"] <= row["end_ns"]
            and a["begin_ns"] // 1000
            <= int(event["begin"])
            <= int(event["complete"])
            <= a["end_ns"] // 1000,
            name,
        )
    total = sum(sizes.values())
    transferred = 0 if resident else total + (-total % 4)
    row.update(
        inner=inner,
        inner_bytes=hit["upload"] - (48 if resident else 24) - transferred,
        archives=sizes,
        reuploaded_bytes=transferred,
        products={n: units[n]["product"] for n in sizes},
        physical=by_name,
        service_union_us=union_duration(
            (int(v["begin"]), int(v["complete"])) for v in by_name.values()
        ),
        binary=p.wrapper.digest(exe),
        binary_bytes=exe.stat().st_size,
    )


def build(
    root,
    report,
    srv,
    tag,
    policy="resolved",
    pie=2,
    graph_id=1,
    *,
    project=None,
    bias=1,
    cleanup=False,
    fault=None,
    redirect=None,
    restart=None,
    attached=False,
    discovery=None,
):
    """Time the real Cargo process and graph lease. Never reuse a build directory on timing runs."""
    import probes

    folder = root / "attempts" / tag
    folder.mkdir()
    target = root / "targets" / (restart or tag)
    exe = target / "release/compiler"
    require(target.exists() == bool(restart), target)
    if srv:
        base = len(srv.rows())
        control = {}
        if fault:
            control["fault"] = fault
            if redirect is not None:
                control["redirect"] = redirect
            errors = srv.path / "stderr"
            before = errors.stat().st_size
        env = environment(report, srv, folder, target, policy, pie, graph_id, **control)
        session = nullcontext() if attached else subject(srv, pie, graph_id)
    else:
        env = p.cargo.delivery.build_env(target)
        session = nullcontext()
    if discovery:
        env.update(
            DISCOVERY_NEXT=env.get("RUSTC_WRAPPER", ""),
            DISCOVERY_RUSTC=env["RUSTC"],
            DISCOVERY_LOG=str(folder),
            **discovery,
        )
    start = clock()
    with session:
        cargo = clock()
        proc = subprocess.run(
            report["command"],
            cwd=project or root / "project",
            env=env,
            capture_output=True,
            timeout=120,
        )
        end = clock()
    close = clock()
    (folder / "cargo.err").write_bytes(proc.stderr)
    (folder / "cargo.out").write_bytes(proc.stdout)
    row = dict(
        tag=tag,
        start_ns=start,
        end_ns=close,
        total_ns=close - start,
        open_ns=cargo - start,
        cargo_exit_ns=end,
        cargo_ns=end - cargo,
        close_ns=close - end,
    )
    events = [
        e
        for e in map(json.loads, proc.stdout.splitlines())
        if e["reason"] == "compiler-artifact"
    ]
    dirty = {e["target"]["name"] for e in events if not e["fresh"]}
    if fault:
        require(proc.returncode and not (folder / "compiler.json").exists(), tag)
        if restart:
            require(
                not dirty
                and {e["target"]["name"] for e in events} == {LEX, BIAS, XID}
                and b"missing current graph receipt for rustc_lexer" in proc.stderr
                and len(srv.rows()) == base,
                proc.stderr[-1600:],
            )
            row["rejected"] = "missing current graph receipt"
        else:
            log = (folder / "program.err").read_text()
            error = errors.read_bytes()[before:].decode()
            reason = {
                "expired": "expired graph handle",
                "crossed": "crossed or expired graph",
                "changed": "stale or absent graph product",
                "header": "crossed or expired graph",
            }[fault]
            require(
                dirty == {LEX, BIAS, XID}
                and not exe.exists()
                and not any(
                    f
                    for f in (target / "release/deps").glob("compiler-*")
                    if not f.suffix
                )
                and log.count("GPU PIE member ") == 3
                and "GPU receipt crate=compiler" not in log
                and "whole backend failed" in log
                and "resident rejected slot=" in error
                and reason in error,
                (tag, error, log[-1500:]),
            )
            require(len(srv.completed(base + 2)) == base + 2, tag)
            row["rejected"] = error
            if fault == "header":
                raw = (folder / "crossed.pie").read_bytes()
                row["header_id"] = int.from_bytes(raw[12:16], "little")
                row["frame_id"] = graph_id
                row["inner"] = checksum(raw[48:])
                require(row["header_id"] == redirect != graph_id, tag)
    else:
        require(not proc.returncode, (tag, proc.stderr[-1800:], proc.stdout[-650:]))
        require(len(events) == 4 and dirty == set(UNITS), tag)
        if cleanup:
            row["panic"] = probes.panic(folder, exe, cleanup=True)
        else:
            g.outputs(exe, bias - 1)
            g.corpus.check_output(exe, ["\u0301"], bias)
        if srv:
            row.update(policy=policy, pie=pie, graph_id=graph_id if pie == 2 else None)
            verify(row, srv, folder, target, base, bias)
        else:
            row.update(binary=p.wrapper.digest(exe))
    write(folder / "sample.json", row)
    print(tag, row["total_ns"] / 1e6, "ms", flush=True)
    return row


def parity(rows):
    for policy in {r["policy"] for r in rows}:
        group = [r for r in rows if r["policy"] == policy]
        require(all(r["products"] == group[0]["products"] for r in group), policy)
    for name in (XID, BIAS):
        require(len({r["products"][name] for r in rows}) == 1, name)
    for key in ("binary", "inner", "inner_bytes", "lexer_payload"):
        require(
            all(r[key] == rows[0][key] for r in rows),
            (key, [(r["tag"], r[key]) for r in rows]),
        )


def profile(root, report, pie, *, controller=None):
    """One trace per protocol. Include transfers for the pinned runtime DSOs."""
    label = f"trace-pie{pie}"
    manager = service(root, report, label, "gpu", trace=True)
    if controller:
        manager = controller(manager, label)
    with manager as srv:
        row = build(root, report, srv, label, pie=pie)
    with sqlite3.connect(f"file:{srv.path}/device.sqlite?mode=ro", uri=True) as db:
        ops = db.execute("""SELECT value,gridX,blockX,k.start,k.end,k.contextId,k.streamId,k.globalPid
            FROM CUPTI_ACTIVITY_KIND_KERNEL k JOIN StringIds ON shortName=id ORDER BY k.start""").fetchall()
        copies = db.execute("""SELECT copyKind,bytes,start,end,contextId,streamId FROM CUPTI_ACTIVITY_KIND_MEMCPY
            ORDER BY start""").fetchall()
    write(
        srv.path / "timeline.json",
        dict(
            kernels=ops,
            copies=copies,
            trace=p.wrapper.digest(srv.path / "device.nsys-rep"),
        ),
    )
    names = [k[0] for k in ops]
    require(
        len({k[7] for k in ops}) == 1
        and len({k[5] for k in ops} | {v[4] for v in copies}) == 1,
        label,
    )
    require(
        names.index("frame")
        < names.index("lex_files")
        < names.index("lower_bundle")
        < names.index("exportLibrary")
        < names.index("runtimeSeal")
        < names.index("lower_wide")
        < names.index("selectArchives")
        < names.index("commitImage")
        < len(names) - 1
        and names.index("export_literal") < names.index("lower_wide")
        and names[-1] == "publish",
        names,
    )
    lib = load(root / "attempts" / label / "rustc_lexer.json")["worker"]
    events = row["physical"]
    uploads = [events[n]["upload"] for n in (XID, BIAS)]
    dsos = [
        Path(report["runtime"]["PIE_" + k]).stat().st_size
        for k in ("STD", "GCC", "LIBC")
    ]
    consumer = row["inner_bytes"] + row["reuploaded_bytes"]
    h2d = [v[1] for v in copies if v[0] == 1]
    d2h = [v[1] for v in copies if v[0] == 2]
    d2d = [v[1] for v in copies if v[0] == 8]
    require(
        all(v[0] in (1, 2, 8) for v in copies)
        and sorted(h2d) == sorted([*uploads, lib["upload_bytes"], *dsos, consumer])
        and h2d[-1] == consumer
        and sorted(d2d)
        == sorted(int(v["bytes"]) for v in row.get("retained", []) if int(v["bytes"]))
        and d2h == [lib["terminal_bytes"]],
        copies,
    )
    union = union_duration((k[3], k[4]) for k in ops)
    # Mapped host writes bypass CUPTI memcpy records. Include the two
    # status words per reply and the instrumented worker's counter blocks.
    readbacks = [
        worker.fields(line[4:])
        for line in (srv.path / "stderr").read_text().splitlines()
        if line.startswith("GPU whole ")
    ]
    require(
        [int(v["elf"]) for v in readbacks] == [events[n]["elf"] for n in (XID, BIN)],
        readbacks,
    )
    mapped = {n: int(v["readback"]) for n, v in zip((XID, BIN), readbacks)}
    mapped[BIAS] = 8 + events[BIAS]["metadata"]
    return dict(
        sample=row,
        context=ops[0][5],
        kernels=names,
        copies=copies,
        union_us=union / 1000,
        overlap_us=(sum(k[4] - k[3] for k in ops) - union) / 1000,
        h2d=sum(h2d),
        consumer_h2d=consumer,
        d2h=sum(d2h),
        d2d=sum(d2d),
        mapped_readback=mapped,
        mapped_payload={
            n: events[n]["metadata" if n == BIAS else "elf"] for n in (XID, BIAS, BIN)
        },
    )


def providers(root, report, row):
    import probes

    exe = root / "targets" / row["tag"] / "release/compiler"
    folder = root / "attempts" / row["tag"]
    symbols = c.output("readelf", "--dyn-syms", "-W", exe)
    allocators = {}
    for prefix, count, op in re.findall(
        r"(\S+?)(\d+)___rust_(alloc_zeroed|alloc|dealloc|realloc)\b", symbols
    ):
        private = "___rdl_" + op
        allocators[prefix + str(len(private)) + private] = (
            prefix + count + "___rust_" + op
        )
    require(len(allocators) == 4, allocators)
    libs = report["runtime"]
    observed = runtime["verify"](
        exe, Path(libs["PIE_STD"]), Path(libs["PIE_LOADER"]), folder, allocators
    )
    require(
        sorted(observed["libraries"].values(), key=lambda x: x["path"])
        == sorted(
            [runtime["identity"](Path(v)) for v in libs.values()],
            key=lambda x: x["path"],
        ),
        observed["libraries"],
    )
    observed["panic"] = probes.panic(folder, exe)
    return observed


def controls(root, report, reference):
    import probes

    rows = {}
    edit = shutil.copytree(root / "project", root / "edited")
    bias = edit / "bench-input/src/lib.rs"
    bias.write_text("pub const BIAS: u32 = 9;\n")
    cleanup = shutil.copytree(root / "project", root / "cleanup")
    main = cleanup / "compiler/src/main.rs"
    src = main.read_text()
    require(src.count("let value =") == 1, main)
    main.write_text(src.replace("let value =", probes.CLEANUP + "\nlet value ="))
    rows["stock-edit"] = build(root, report, None, "stock-edit", project=edit, bias=9)
    rows["stock-panic"] = build(
        root, report, None, "stock-panic", project=cleanup, cleanup=True
    )
    with service(root, report, "controls", "gpu") as srv:

        def check(tag, graph_id, **kw):
            rows[tag] = build(root, report, srv, tag, graph_id=graph_id, **kw)

        check("changed-handle", 1, fault="changed")
        check("expired-handle", 2, fault="expired", redirect=1)
        with subject(srv, 2, 3):
            # Keep all three products in a live independent graph. The bad
            # key is rejected before that graph can be consumed.
            check("ready-sibling", 3, fault="changed", attached=True)
            check("crossed-handle", 4, fault="crossed", redirect=3)
            check("crossed-header", 5, fault="header", redirect=3)
            require(
                rows["crossed-header"]["inner"] == reference["inner"],
                "stale header input",
            )
            # Both bad routes must leave graph 3 available. Replay the
            # saved PIE2 with the matching transport and verify all bytes.
            folder = root / "attempts" / "ready-sibling"
            peer = load(folder / "config.json")
            packet = (root / "attempts/crossed-header/crossed.pie").read_bytes()
            for tag in ("ready-sibling", "crossed-handle", "crossed-header"):
                for name in (LEX, XID, BIAS):
                    record = load(root / "attempts" / tag / (name + ".json"))
                    require(record["product"] == reference["products"][name], tag)
            env = peer["program_env"]
            before = len(srv.rows())
            response = subprocess.run(
                [worker.CLIENT],
                input=packet,
                env=env,
                capture_output=True,
                check=True,
                timeout=30,
            ).stdout
            request, product = struct.unpack("<QQ", response[-16:])
            exe = response[:-16]
            (event,) = srv.completed(before + 1)[before:]
            require(
                checksum(packet) == event["request"] == f"{request:016x}"
                and checksum(exe) == event["object"] == f"{product:016x}"
                and hashlib.sha256(exe).hexdigest() == reference["binary"],
                "sibling consume failed",
            )
            rows["sibling-recovered"] = event
        check("clean-retry", 6)
        parity([reference, rows["clean-retry"]])
        check("cleanup-panic", 7, project=cleanup, cleanup=True)
        check("edit-archive", 7, project=edit, bias=9, pie=1)
        check("edit-resident", 8, project=edit, bias=9)
        parity([rows["edit-archive"], rows["edit-resident"]])
        changed = rows["edit-resident"]
        require(
            changed["products"][BIAS] != reference["products"][BIAS]
            and changed["inner"] != reference["inner"]
            and changed["binary"] != reference["binary"],
            "BIAS ignored",
        )
        # The worker permits eight live graphs. Any leaked lease from a failed
        # consumer or a completed build prevents filling all eight slots.
        with ExitStack() as stack:
            for graph_id in range(9, 17):
                stack.enter_context(subject(srv, 2, graph_id))
            rows["reopened"] = 8
    with service(root, report, "restart", "gpu") as srv:
        folder = root / "attempts" / "unchanged"
        folder.mkdir()
        target = root / "targets" / "edit-resident"
        env = environment(report, srv, folder, target, "resolved", 2, 2)
        proc = subprocess.run(
            report["command"], cwd=edit, env=env, capture_output=True, timeout=120
        )
        (folder / "cargo.err").write_bytes(proc.stderr)
        (folder / "cargo.out").write_bytes(proc.stdout)
        artifacts = [
            e
            for e in map(json.loads, proc.stdout.splitlines())
            if e["reason"] == "compiler-artifact"
        ]
        require(
            not proc.returncode
            and len(artifacts) == 4
            and {e["target"]["name"] for e in artifacts if e["fresh"]} == set(UNITS)
            and not srv.rows(),
            proc.stderr[-1600:],
        )
        rows["no_op"] = True
        g.corpus.edit(edit, BIN, "leaf")
        rows["restart"] = build(
            root,
            report,
            srv,
            "after-restart",
            project=edit,
            fault="restart",
            restart="edit-resident",
        )
    return rows


def screen(root, report, reference):
    groups = report["steady"] = []
    rng = random.Random(162)
    variants = {f"{dev}-pie{pie}": (dev, pie) for dev in p.DEVICES for pie in (1, 2)}
    names = ["stock", *variants]
    with ExitStack() as stack:
        services = {
            dev: stack.enter_context(service(root, report, "steady-" + dev, dev))
            for dev in p.DEVICES
        }
        for i in range(4):
            rows = {}
            for name in rng.sample(names, len(names)):
                tag = f"steady-{i}-{name}"
                if name == "stock":
                    rows[name] = build(root, report, None, tag)
                else:
                    dev, pie = variants[name]
                    rows[name] = build(
                        root, report, services[dev], tag, pie=pie, graph_id=i + 1
                    )
                    parity([reference, rows[name]])
            groups.append(rows)
            write(root / f"group-{i}.json", rows)
    report["steady_services"] = {dev: srv.stats for dev, srv in services.items()}
    summary = report["medians"] = {}
    for name in names:

        def mid(f):
            return median(f(group[name], group) for group in groups[1:])

        m = summary[name] = dict(
            total_ms=mid(lambda r, g: r["total_ns"] / 1e6),
            speedup=mid(lambda r, g: g["stock"]["total_ns"] / r["total_ns"]),
            close_ms=mid(lambda r, g: r["close_ns"] / 1e6),
        )
        if name in variants:
            dev, pie = variants[name]
            m.update(
                service_union_ms=mid(lambda r, g: r["service_union_us"] / 1000),
                aggregate_service_ms=mid(
                    lambda r, g: (
                        sum(
                            int(v["complete"]) - int(v["begin"])
                            for v in r["physical"].values()
                        )
                        / 1e3
                    )
                ),
                vs_cpu=mid(lambda r, g: g[f"cpu-pie{pie}"]["total_ns"] / r["total_ns"]),
                saved_ms=mid(
                    lambda r, g: (g[f"{dev}-pie1"]["total_ns"] - r["total_ns"]) / 1e6
                ),
            )
        print(name, m, flush=True)


def main(smoke, device, policy, pie, development):
    require(
        smoke or not any((device, policy, pie)), "partial selections require --smoke"
    )
    root, report = prepare(development)
    rows = report["samples"] = {}
    for dev in [device] if device else p.DEVICES:
        with service(root, report, "service-" + dev, dev) as srv:
            graph_id = 0
            for entry in [policy] if policy else p.POLICIES:
                for which in [pie] if pie else (1, 2):
                    graph_id += 1
                    tag = f"native-{dev}-{entry}-pie{which}"
                    rows[tag] = build(root, report, srv, tag, entry, which, graph_id)
        report.setdefault("services", {})[dev] = srv.stats
    parity(list(rows.values()))
    if not smoke:
        archive, resident = report["traces"] = [
            profile(root, report, pie) for pie in (1, 2)
        ]
        reference = resident["sample"]
        parity([reference, archive["sample"], *rows.values()])
        saved = report["saved_h2d"] = archive["consumer_h2d"] - resident["consumer_h2d"]
        require(saved == archive["sample"]["reuploaded_bytes"] > 0, saved)
        report["loader"] = providers(root, report, reference)
        report["controls"] = controls(root, report, reference)
        screen(root, report, reference)
    write(root / "results.json", report)
    print(root / "results.json", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--development", action="store_true")
    cli.add_argument("--smoke", action="store_true")
    cli.add_argument("--device", choices=p.DEVICES)
    cli.add_argument("--policy", choices=p.POLICIES)
    cli.add_argument("--pie", type=int, choices=(1, 2))
    main(**vars(cli.parse_args()))
