"""One trusted Cargo socket, one LPB1 publisher and eight independent rustc processes."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import re
import secrets
import socket
import struct
import tempfile
import threading
import traceback
from types import SimpleNamespace


def generation(p, root, report, worker):
    """Keep the launcher's pinned executables and sysroot stable across builds."""
    info = p.read(root / "identity.json")
    files = [
        p.control.CONTROL / "inputs.json",
        p.FORK,
        p.cargo.STOCK,
        Path(p.wrapper.__file__),
        Path(p.existing["__file__"]),
        Path(__file__),
        p.resident.CLIENT,
        worker,
    ]
    p.require(
        p.wrapper.digest(worker) == info["workers"][worker.name]["sha256"], worker
    )
    for name, digest in report["tools"].items():
        tool = root / name
        p.require(p.wrapper.digest(tool) == digest, tool)
        files.append(tool)
    for compiler in (p.FORK, p.cargo.STOCK):
        files.extend((compiler.parents[1] / "lib").glob("librustc_driver*.so"))
    libs = p.control.SYSROOT / "lib/rustlib/aarch64-unknown-linux-gnu/lib"
    files.extend(f for f in libs.iterdir() if f.is_file())
    stamp = p.service["stamp"]
    pinned = {f: stamp(f) for f in files}

    def check():
        p.require(
            all(stamp(f) == pin for f, pin in pinned.items()),
            "stale compiler generation",
        )

    return check


class Router:
    def __init__(self, p, root, names, publisher, programs, srv, stats, check):
        self.p, self.root, self.stats = p, root, stats
        self.publisher, self.srv = publisher, srv
        self.programs, self.check = programs, check
        self.gates = [threading.Lock() for _ in programs]
        self.library = threading.Lock()
        self.assignment = threading.Lock()
        self.rotations = {}
        self.destinations = {}
        self.published = {}
        for program in programs:
            program.published = self.published
        self.indices = {name: i for i, name in enumerate(names)}
        project = root / "path/workspace"
        self.sources = {
            "rustc_lexer": root / "path/rustc_lexer/src/lib.rs",
            "bench_input": project / "bench-input/src/lib.rs",
            "unicode_xid": p.cargo.unicode_source("unicode-xid", "0.2.6"),
        }
        for name, i in self.indices.items():
            self.sources[name] = (
                project / "compiler/src" / (f"consumer{i}.rs" if i else "main.rs")
            )

    def validate(self, folder, cwd, stock, name, args):
        p = self.p
        p.require(
            stock == str(p.cargo.STOCK)
            and name in self.sources
            and folder.parent == self.root / "attempts"
            and folder.resolve(strict=True) == folder
            and re.fullmatch(r"[a-zA-Z0-9_-]{9,128}", folder.name),
            folder,
        )
        p.require(
            args.count("--crate-name") == args.count("--out-dir") == 1
            and "--sysroot" not in args
            and all("\n" not in s for s in args),
            name,
        )
        (source,) = [Path(s) for s in args if s.endswith(".rs")]
        project = self.root / "path/workspace"
        expected = self.sources[name]
        p.require(
            (Path(cwd) / source).resolve(strict=True) == expected
            and Path(cwd) in (project, expected.parents[1]),
            (name, cwd, source),
        )
        out = Path(args[args.index("--out-dir") + 1])
        launch = folder / "target.json"
        p.require(launch.resolve(strict=True) == launch, launch)
        target = Path(p.read(launch))
        p.require(
            target.parent == self.root / "targets"
            and out == target / "release/deps"
            and out.resolve(strict=True) == out,
            ("wrong target", out, target),
        )
        with self.assignment:
            p.require(
                self.destinations.setdefault(folder, target) == target,
                "changed attempt target",
            )
        for i, arg in enumerate(args):
            if arg == "--extern":
                dep = Path(args[i + 1].split("=", 1)[1])
                p.require(dep.parent == out and dep.resolve(strict=True) == dep, dep)
        return out

    def publish(self, folder, cwd, args, begin, out):
        p = self.p
        receipt = dict(begin_ns=begin, ticket=secrets.token_hex(16), cwd=cwd)
        args = [
            str((Path(cwd) / s).resolve()) if s.endswith(".rs") else s for s in args
        ]
        with self.library:
            try:
                reply = p.wrapper.deliver(
                    folder,
                    self.publisher.cfg,
                    args,
                    receipt,
                    execute=self.publisher.execute,
                    submit=lambda *a: p.submit(self.srv, *a),
                )
                (member,) = [
                    s for s in receipt["members"] if s.endswith(".resident_gpu.rcgu.o")
                ]
                archive = out / (
                    "lib" + member.removesuffix(".resident_gpu.rcgu.o") + ".rlib"
                )
                p.require(
                    "published_ns" in receipt
                    and archive.parent == out
                    and archive.resolve(strict=True) == archive
                    and p.wrapper.digest(archive) == receipt["archive"],
                    "stale dependency",
                )
                self.published[archive] = receipt["archive"]
                return b"0" + reply
            finally:
                p.write(folder / "receipt.json", receipt)
                self.stats["requests"].append(
                    dict(
                        folder=folder.name,
                        ticket=receipt["ticket"],
                        ok="published_ns" in receipt,
                    )
                )

    def consumer(self, folder, cwd, name, args, begin):
        directory = folder / name
        directory.mkdir()
        (archive,) = [
            Path(a.split("=", 1)[1]) for a in args if a.startswith("rustc_lexer=")
        ]
        # A re-used target is identified by its exact dependency path. Only a
        # successful publisher can create the pin shared by every rustc process.
        with self.library:
            cfg = dict(program="native", prior_archive=self.published.get(archive))
        with self.assignment:
            turn = self.rotations.setdefault(folder, len(self.rotations))
            slot = (self.indices[name] + turn) % len(self.programs)
            program = self.programs[slot]
            row = dict(
                folder=folder.name,
                name=name,
                slot=slot,
                pid=program.proc.pid,
                begin_ns=begin,
                ok=False,
            )
            self.stats["consumers"].append(row)
        try:
            with self.gates[slot]:
                reply = program.compile(directory, cwd, args, cfg, begin)
                row["ok"] = True
                return b"0" + reply
        finally:
            row["end_ns"] = self.p.clock()

    def request(self, data):
        folder, cwd, stock, *args = data.decode().split("\0")
        folder = Path(folder)
        name = args[args.index("--crate-name") + 1]
        begin = self.p.clock()
        out = self.validate(folder, cwd, stock, name, args)
        with (folder / (name + ".dispatch")).open("x") as f:
            json.dump(dict(cwd=cwd, command=[stock, *args], begin_ns=begin), f)
        if name in ("bench_input", "unicode_xid"):
            return b"E"
        self.check()
        if name == "rustc_lexer":
            return self.publish(folder, cwd, args, begin, out)
        return self.consumer(folder, cwd, name, args, begin)

    def serve(self, sock):
        with sock, sock.makefile("rb") as stream:
            sock.settimeout(90)
            try:
                _, uid, _ = struct.unpack(
                    "3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
                )
                self.p.require(uid == os.geteuid(), "untrusted client")
                reply = self.request(stream.read())
            except self.p.wrapper.CompilerError as error:
                reply = b"1" + error.diagnostics
            except Exception:
                reply = b"1" + traceback.format_exc().encode()
            sock.sendall(reply)


@contextmanager
def session(root, report, p, label, mode, names, trace=False, interceptor=None):
    """Cargo owns DELIVERY_ATTEMPT. The selector and server identity stay fixed."""
    p.require(
        mode in ("gpu", "cpu", "serial")
        and list(names) == ["compiler"] + [f"compiler{i}" for i in range(1, 8)],
        (mode, names),
    )
    cfg = report["config"]
    p.require(
        Path(cfg["lib"]) == root / "path/rustc_lexer/src/lib.rs"
        and Path(cfg["project"]) == root / "path/workspace",
        "unexpected workspace",
    )
    device = "cpu" if mode == "cpu" else "gpu"
    worker = root / "shared" / device
    logs = root / label
    logs.mkdir()
    stats = report["sessions"][label] = dict(mode=mode, requests=[], consumers=[])
    start = p.clock()
    check = generation(p, root, report, worker)
    with ExitStack() as stack:
        temp = Path(stack.enter_context(tempfile.TemporaryDirectory(dir="/dev/shm")))
        srv = p.resident.Service(
            logs / device,
            slots=8,
            mode="serial" if mode == "serial" else "live",
            executable=worker,
            warm=True,
            trace=trace,
        )
        srv.settings.update(LPB_ATTEMPTS=str(root / "attempts"), LEXER_LOCKED="1")
        stack.enter_context(srv)

        def verify_device():
            if device == "cpu":
                maps = Path(f"/proc/{srv.pid}/maps").read_text()
                p.require(
                    not re.search(r"cuda|nvidia", maps, re.I), "GPU in CPU worker"
                )

        verify_device()
        stack.callback(verify_device)
        shared = {device: srv.env["GPU_WHOLE_SOCKET"]}
        publisher = p.existing["Driver"](
            stack, root, shared, cfg, "typed", device, temp, logs, srv.env
        )
        view = srv
        if interceptor:
            view = SimpleNamespace(
                env=dict(
                    srv.env, GPU_WHOLE_SOCKET=stack.enter_context(interceptor(srv))
                )
            )
        selector = ",".join(names)
        programs = [
            p.Program(
                stack, root, logs / f"program-{i}.stderr", view, selector=selector
            )
            for i in range(len(names))
        ]
        router = Router(p, root, names, publisher, programs, srv, stats, check)
        path = str(temp / "driver.sock")
        listener = stack.enter_context(socket.socket(socket.AF_UNIX))
        listener.bind(path)
        listener.listen(16)
        listener.settimeout(0.1)
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=10))
        stop = threading.Event()
        pending = []

        def accept():
            while not stop.is_set():
                try:
                    sock, _ = listener.accept()
                except TimeoutError:
                    continue
                pending.append(pool.submit(router.serve, sock))

        thread = threading.Thread(target=accept, daemon=True)
        thread.start()
        env = p.program_env(p.resident.CLIENT, srv, selector=selector)
        env.update(
            RUSTC_WRAPPER=str(root / "client"),
            ITERATOR_SOCKET=path,
            LPB_FORK=str(p.FORK),
            LPB_WRAPPER=str(root / "client"),
            RUSTC_GPU_LIBRARY="typed",
        )
        stats.update(
            startup_ns=p.clock() - start,
            program_pids=[c.proc.pid for c in programs],
            processes={k: c.pid for k, c in publisher.procs.items()},
            server=srv.stats,
        )
        try:
            yield env, srv, stats
        finally:
            stop.set()
            thread.join(5)
            p.require(not thread.is_alive(), "dispatch thread did not stop")
            for future in pending:
                future.result()
