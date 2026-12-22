"""Exercise fresh graph identities, interrupted Cargo clients and live sibling imports."""

from contextlib import ExitStack
from itertools import count
import json
import os
from pathlib import Path
import re
import select
import shutil
import signal
import subprocess
import time
from types import SimpleNamespace


def wait_for(item, name):
    marker = item.folder / name
    stop = time.monotonic() + 30
    while time.monotonic() < stop:
        fields = {"active": 2, "publishing": 1}.get(name)
        if marker.exists() and (
            fields is None or len(marker.read_text().split()) == fields
        ):
            return marker
        if item.process.poll() is not None:
            break
        time.sleep(0.0005)
    raise RuntimeError(
        (item.folder, name, (item.folder / "cargo.err").read_text()[-1500:])
    )


def start(
    g, root, report, stack, srv, ident, tag, project, bias, *, reuse=None, **extra
):
    target = root / "targets" / (reuse[0] if reuse else tag)
    folder = root / "attempts" / tag
    folder.mkdir()
    g.require(target.exists() == bool(reuse), target)
    control = {}
    if reuse:
        from graph_control import close_graph, inherit_graph

        _, parent, inherited = reuse
        inherit_graph(srv, ident, parent, mask(g, inherited))
        stack.callback(close_graph, srv, ident)
        control["inherit"] = inherited
    else:
        stack.enter_context(g.subject(srv, 2, ident))
    env = g.environment(report, srv, folder, target, "resolved", 2, ident, **control)
    env.update(extra)
    out = stack.enter_context((folder / "cargo.out").open("xb"))
    err = stack.enter_context((folder / "cargo.err").open("xb"))
    begin = g.clock()
    proc = stack.enter_context(
        subprocess.Popen(
            report["command"], cwd=project, env=env, stdout=out, stderr=err
        )
    )
    return SimpleNamespace(
        tag=tag,
        process=proc,
        folder=folder,
        project=project,
        target=target,
        bias=bias,
        ident=ident,
        begin=begin,
    )


def finish(g, srv, item, reason=None):
    code = item.process.wait(timeout=45)
    end = g.clock()
    folder = item.folder
    err = (folder / "cargo.err").read_text()
    events = [
        e
        for e in map(json.loads, (folder / "cargo.out").read_text().splitlines())
        if e["reason"] == "compiler-artifact"
    ]
    exe = item.target / "release/compiler"
    deps = item.target / "release/deps"
    g.require("failed to connect to jobserver" not in err, err[-1200:])
    row = dict(
        tag=item.tag,
        graph_id=item.ident,
        code=code,
        start_ns=item.begin,
        end_ns=end,
        dirty=[e["target"]["name"] for e in events if not e["fresh"]],
    )
    if reason:
        g.require(
            code != 0
            and reason in err
            and not exe.exists()
            and not (folder / "compiler.json").exists()
            and g.BIN not in row["dirty"]
            and not any(p for p in deps.glob("compiler-*") if not p.suffix),
            (item.tag, err[-1600:]),
        )
        row["rejected"] = reason
        return row
    g.require(code == 0 and set(row["dirty"]) == set(g.UNITS), (item.tag, err[-1600:]))
    g.g.outputs(exe, item.bias - 1)
    g.g.corpus.check_output(exe, ["\u0301"], item.bias)
    units = {n: g.load(folder / (n + ".json")) for n in g.UNITS}
    for name, rec in units.items():
        g.require(
            rec["native"]["server_pid"] == srv.native_stats["server_pid"]
            and rec["graph_id"] == item.ident
            and rec["attempt"] == str(folder)
            and all(
                Path(p).parent == deps and g.p.wrapper.digest(Path(p)) == h
                for p, h in rec["artifacts"].items()
            ),
            (item.tag, name),
        )
        if name in (g.BIAS, g.BIN):
            g.require(rec["cwd"] == str(item.project), rec["cwd"])
        (dep,) = [Path(p) for p in rec["artifacts"] if p.endswith(".d")]
        contents = dep.read_text()
        g.require(
            str(deps) in contents
            and ".stage/" not in contents
            and all(
                str(src) in contents
                or str(Path(src).relative_to(item.project)) in contents
                for src in rec["sources"]
            ),
            dep,
        )
    (nonce,) = re.findall(
        r"^GPU resident nonce=(\d+) bytes=\d+$",
        (folder / "program.err").read_text(),
        re.M,
    )
    keys = {int(nonce), units[g.BIAS]["nonce"], units[g.XID]["nonce"]}
    requests = [s for s in srv.rows() if s["nonce"] in keys]
    g.require(len(requests) == 3, keys)
    view = SimpleNamespace(log=srv.log, completed=lambda _: requests)
    row.update(policy="resolved", pie=2)
    g.verify(row, view, folder, item.target, 0, item.bias)
    g.require(row["binary"] == units[g.BIN]["binary"], item.tag)
    return row


def cancel(g, item, *, publishing=False):
    import native

    marker = wait_for(item, "publishing" if publishing else "active")
    pid, *children = map(int, marker.read_text().split())
    # Hold a pidfd before checking ownership. Never signal a recycled process.
    fd = os.pidfd_open(pid)
    try:
        g.require(
            Path(f"/proc/{pid}/exe").samefile(native.CLIENT)
            and f"PPid:\t{item.process.pid}"
            in Path(f"/proc/{pid}/status").read_text().splitlines()
            and f"GRAPH_ATTEMPT={item.folder}".encode()
            in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0"),
            item.tag,
        )
        signal.pidfd_send_signal(fd, signal.SIGKILL)
        g.require(select.select([fd], [], [], 5)[0], item.tag)
    finally:
        os.close(fd)
    if publishing:
        return dict(client=pid, phase="after dep-info rename")
    (child,) = children
    # A compiler already running may finish in its private directory.
    # No child has permission through the protocol to publish to Cargo.
    stop = time.monotonic() + 10
    while Path(f"/proc/{child}").exists() and time.monotonic() < stop:
        time.sleep(0.001)
    g.require(not Path(f"/proc/{child}").exists(), child)
    return dict(client=pid, session=child, phase="before publication")


def mask(g, keep):
    return sum(1 << i for i, n in enumerate((g.LEX, g.XID, g.BIAS)) if n in keep)


def publication(g, root, report, srv, ids, *, lexer=False):
    """Interrupt a real edit, then retry with exactly the same Cargo target."""
    import edits
    import native
    from graph_control import close_graph, inherit_graph

    if lexer:
        prefix, unit, case = "lexer-publication-", g.LEX, g.LEX
        work, report, private = edits.project(g, root, report, case, prefix=prefix)
    else:
        prefix, unit, case = "publication-", g.BIAS, "public"
        work = shutil.copytree(root / "project", root / (prefix + "project"))
        private = None
    tag = prefix + "prime"
    receipt = unit + ".json"
    target = root / "targets" / tag
    origin = root / "attempts" / tag
    parent = next(ids)
    with g.subject(srv, 2, parent):
        prime = g.build(
            root, report, srv, tag, graph_id=parent, project=work, attached=True
        )
        digest = g.p.wrapper.digest
        receipts = {
            n: dict(tag=tag, parent=parent, sha256=digest(origin / (n + ".json")))
            for n in (g.XID, g.LEX, g.BIAS)
        }
        keep = {n: receipts[n] for n in receipts if n != unit}
        previous = g.load(origin / receipt)
        lib = Path(previous["path"])
        meta = lib.with_suffix(".rmeta")
        (dep,) = [Path(p) for p in previous["artifacts"] if p.endswith(".d")]
        stamp = lib.with_name("." + lib.name + ".native-generation")
        g.require(stamp.read_text() == receipts[unit]["sha256"], stamp)
        delta = edits.mutate(g, work, case, private)
        with ExitStack() as stack:
            interrupted = start(
                g,
                root,
                report,
                stack,
                srv,
                next(ids),
                prefix + "stop",
                work,
                1 + delta,
                reuse=(tag, parent, keep),
                NATIVE_INTERRUPT=unit,
            )
            folder = interrupted.folder
            wait_for(interrupted, "publishing")
            stage = folder / (unit + ".stage")
            g.require(
                dep.is_file()
                and not (stage / dep.name).exists()
                and all(
                    (stage / p.name).is_file() and not p.exists() for p in (lib, meta)
                )
                and not stamp.read_bytes(),
                folder,
            )
            stop = cancel(g, interrupted, publishing=True)
            stop["code"] = interrupted.process.wait(timeout=45)
            err = (folder / "cargo.err").read_text()
            g.require(
                stop["code"]
                and "SIGKILL" in err
                and not (folder / receipt).exists()
                and not (folder / "compiler.json").exists()
                and not (folder / "program.err").exists()
                and not lib.exists()
                and not meta.exists()
                and not stamp.read_bytes(),
                (folder, err[-1500:]),
            )
        # A previous executable may still be hard-linked at Cargo's public path.
        # It must be byte-for-byte the original and carry no new receipt.
        exe = target / "release/compiler"
        stop["previous_binary"] = digest(exe) if exe.exists() else None
        g.require(stop["previous_binary"] in (None, prime["binary"]), stop)

        # Replay the previous compiler invocation against the old, authentic
        # receipts. Fail at the generation check before entering rustc_driver.
        probe = root / "attempts" / (prefix + "probe")
        probe.mkdir()
        child = next(ids)
        inherit_graph(srv, child, parent, 7)
        try:
            env = g.environment(
                report, srv, probe, target, "resolved", 2, child, inherit=receipts
            )
            args = g.load(origin / "compiler.json")["args"]
            rejected = subprocess.run(
                [native.CLIENT, env["RUSTC"], *args],
                cwd=work,
                env=env,
                capture_output=True,
                timeout=30,
            )
            (probe / "client.err").write_bytes(rejected.stderr)
            reason = "incomplete or superseded native publication"
            g.require(
                rejected.returncode
                and reason.encode() in rejected.stderr
                and not (probe / "program.err").exists()
                and not (probe / "compiler.json").exists(),
                rejected.stderr[-1500:],
            )
            stop["rejected"] = reason
        finally:
            close_graph(srv, child)

        child = next(ids)
        inherit_graph(srv, child, parent, mask(g, keep))
        try:
            row, folder, base = edits.cargo(
                g,
                root,
                report,
                srv,
                work,
                target,
                prefix + "retry",
                child,
                keep,
                {unit, g.BIN},
            )
            g.verify(row, srv, folder, target, base, 1 + delta, inherit=keep)
            current = g.load(folder / receipt)
            g.require(
                Path(current["path"]) == lib
                and stamp.read_text() == digest(folder / receipt)
                and current["metadata"] != previous["metadata"]
                and current["source_sha256"] != previous["source_sha256"]
                and row["binary"] != prime["binary"]
                and all(digest(Path(p)) == v for p, v in current["artifacts"].items()),
                folder,
            )
            g.g.outputs(exe, delta)
            row["import"] = edits.stock_client(g, target, folder, case)
        finally:
            close_graph(srv, child)
    return dict(target=str(target), prime=prime, interruption=stop, retry=row)


def run(g, root, report, service):
    import edits

    rows = {}
    other = shutil.copytree(root / "project", root / "second")
    scalar = other / "bench-input/src/lib.rs"
    scalar.write_text("pub const BIAS: u32 = 9;\n")
    ids = count(501)
    with service(g, root, report, "isolation", "gpu") as srv:
        server = srv.native_stats["server_pid"]

        def launch(stack, tag, second=False, **env):
            return start(
                g,
                root,
                report,
                stack,
                srv,
                next(ids),
                tag,
                other if second else root / "project",
                9 if second else 1,
                **env,
            )

        def record(item, reason=None):
            rows[item.tag] = finish(g, srv, item, reason)

        with ExitStack() as stack:
            a = launch(stack, "control-good-a")
            b = launch(stack, "control-good-b", True)
            record(a)
            record(b)
            g.require(
                rows[a.tag]["binary"] != rows[b.tag]["binary"], "ignored source edit"
            )
            rows["stock_import"] = edits.stock_client(g, a.target, a.folder, "original")
            for item in (a, b):
                rec = g.load(item.folder / "bench_input.json")
                g.require(int(rec["value"]) == item.bias, item.tag)

        # Both Cargo clients are waiting in their binary wrappers, with
        # three complete producers apiece and two distinct graph handles.
        with ExitStack() as stack:
            left = launch(stack, "control-cross-a", NATIVE_GATE="1")
            right = launch(stack, "control-cross-b", True, NATIVE_GATE="1")
            for item in (left, right):
                wait_for(item, "waiting")
            receipts = [item.folder / "bench_input.json" for item in (left, right)]
            x, y = [p.read_bytes() for p in receipts]
            g.require(
                x != y
                and json.loads(x)["source_sha256"] != json.loads(y)["source_sha256"],
                "same receipts",
            )
            receipts[0].write_bytes(y)
            receipts[1].write_bytes(x)
            for item in (left, right):
                (item.folder / "resume").touch()
            for item in (left, right):
                record(item, "crossed producer receipt")
            for item in (a, b):
                g.require(
                    g.p.wrapper.digest(item.target / "release/compiler")
                    == rows[item.tag]["binary"],
                    item.tag,
                )
                g.g.outputs(item.target / "release/compiler", item.bias - 1)

        for mode, reason in (
            ("source", "stale source"),
            ("metadata", "stale metadata"),
        ):
            with ExitStack() as stack:
                item = launch(stack, "stale-" + mode, True, NATIVE_GATE="1")
                wait_for(item, "waiting")
                if mode == "metadata":
                    lib = Path(g.load(item.folder / "bench_input.json")["path"])
                    lib.with_suffix(".rmeta").write_bytes(b"invalid")
                else:
                    scalar.write_text("pub const BIAS: u32 = 8;\n")
                (item.folder / "resume").touch()
                record(item, reason)
                scalar.write_text("pub const BIAS: u32 = 9;\n")

        with ExitStack() as stack:
            scalar.write_text("pub const BIAS: u32 = ;\n")
            broken = launch(stack, "producer-error", True)
            sibling = launch(stack, "producer-peer")
            record(broken, "native bench_input failed")
            record(sibling)
            g.require(
                not (broken.folder / "bench_input.json").exists()
                and not list((broken.target / "release/deps").glob("libbench_input*")),
                broken.tag,
            )
            err = (broken.folder / "bench_input.err").read_text()
            g.require(
                "error" in err
                and "native bench_input failed"
                not in (sibling.folder / "cargo.err").read_text(),
                err,
            )
            scalar.write_text("pub const BIAS: u32 = 9;\n")

        with ExitStack() as stack:
            interrupted = launch(stack, "cancelled", True, NATIVE_CANCEL="encode")
            sibling = launch(stack, "cancel-peer")
            rows["cancel"] = cancel(g, interrupted)
            record(interrupted, "SIGKILL")
            record(sibling)
            g.require(
                not (interrupted.folder / "rustc_lexer.json").exists()
                and not list(
                    (interrupted.target / "release/deps").glob("*rustc_lexer*")
                ),
                interrupted.tag,
            )

        rows["repair"] = g.build(
            root,
            report,
            srv,
            "control-repair",
            graph_id=next(ids),
            project=other,
            bias=9,
        )
        g.parity([rows["repair"], rows[b.tag]])
        rows["publication"] = publication(g, root, report, srv, ids)
        rows["before_restart"] = dict(srv.native_stats)
    with service(g, root, report, "restarted", "gpu") as srv:
        g.require(server != srv.native_stats["server_pid"], "same driver")
        rows["after_restart"] = g.build(
            root, report, srv, "after-restart", graph_id=501
        )
        rows["restart"] = dict(srv.native_stats)
        g.parity(
            [
                rows["after_restart"],
                rows[a.tag],
                rows["producer-peer"],
                rows["cancel-peer"],
            ]
        )
    return rows
