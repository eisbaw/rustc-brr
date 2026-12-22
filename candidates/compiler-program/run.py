"""One private compiler service for both native stages of a real Cargo build."""

from contextlib import contextmanager, ExitStack
import json
import os
import re
from pathlib import Path
import random
import runpy
import secrets
import shutil
import socket
from statistics import median
import struct
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-service"))
existing = runpy.run_path(str(HERE.parent / "lexer-service/run.py"))
lib, cargo, service = (existing[k] for k in ("lib", "cargo", "service"))
from inputs import FORK, control, write, require
import wrapper, journey

sys.path.insert(0, str(HERE.parent / "whole-batch"))
import resident

clock = time.monotonic_ns
FRAME = struct.Struct("<65s3xIQqII")
POLICIES = lib["POLICIES"]
DEVICES = ("cpu", "gpu")


def read(path):
    return json.loads(path.read_text())


def check_workers(workers, fingerprints):
    expected = "".join(f"{r['sha256']}  {d}\n" for d, r in fingerprints.items())
    require((workers / "workers.sha256").read_text() == expected, "stale original worker")


def setup(*, original_mir=False, linked=False):
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    runs = control.ROOT / "runs"
    workers = runs / ("original-program" if original_mir else "program")
    if linked:
        require(original_mir, "PIE1 requires original lexer exports")
        workers = runs / "program-linked"
    candidate = workers.name if original_mir else HERE.name
    root = Path(tempfile.mkdtemp(prefix=candidate + "-", dir=runs))
    print(root, flush=True)
    (root / "shared").mkdir()
    info["workers"] = {}
    for device in DEVICES:
        path = root / "shared" / device
        shutil.copy2(workers / device, path)
        info["workers"][device] = dict(sha256=wrapper.digest(path))
    if original_mir:
        check_workers(workers, info["workers"])
    for device in DEVICES:
        path = root / "shared" / device
        require(control.output(path, "--version") == control.worker_sources(), path)
    info["backend"] = resident.identity()
    write(root / "identity.json", info)
    _, report = lib["resolved"]["declarations"](root)
    report["tools"] = service["build_tools"](root, {"pack": FORK})
    start = clock()
    cfg = cargo.setup(root)
    cfg.update(trailer=report["trailer"], schema=report["schema"])
    if original_mir:
        cfg["original_mir"] = True
    require(
        cfg["xid"]
        == [
            1446412729,
            696427209,
            "Svh { hash: Fingerprint(11953953993916062301, 7046688648581841191) }",
        ],
        cfg["xid"],
    )
    report.update(pin_ns=clock() - start, config=cfg, command=cargo.BUILD, sessions={})
    write(root / "config.json", report)
    return root, report


def submit(server, folder, cfg, row):
    tag = folder.name.encode()
    data = (
        struct.pack("<III", 0x3142504C, int(cfg["policy"] == "typed"), len(tag))
        + tag
        + b"\0" * (-len(tag) % 4)
    )
    require(24 <= len(data) <= 140, tag)
    nonce = row["library_nonce"] = secrets.randbits(64) or 1
    sent = clock() // 1000

    def header(n):
        return FRAME.pack(server.version.encode(), n, nonce, sent, 0, 0)

    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(45)
        s.connect(cfg["socket"])
        pid, uid, _ = struct.unpack(
            "3i", s.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
        )
        require((pid, uid) == (server.pid, os.geteuid()), "worker replaced")
        s.sendall(header(len(data)) + data)
        s.shutdown(socket.SHUT_WR)
        with s.makefile("rb") as f:
            reply = f.read(FRAME.size)
            n = FRAME.unpack(reply)[1]
            require(0 < n < 4096 and reply == header(n), "crossed library reply")
            body = f.read(n)
            require(len(body) == n and not f.read(1), "malformed library reply")
            return body


def program_env(backend, server=None, *, selector="compiler"):
    return dict(
        RUSTC_GPU_PROGRAM=selector,
        RUSTC_GPU_SOURCE_ABI=control.PIN[:9],
        RUSTC_GPU_BACKEND=str(backend),
        GPU_SSA_MASK="31",
        **({"RUSTC_GPU_PIE": "1"} if getattr(server, "pie", False) else {}),
        **(server.env if server else {}),
    )


def check_dependency(archive, receipt, *, original_mir=False):
    digest = wrapper.digest(archive)
    require(
        "published_ns" in receipt and digest == receipt["archive"],
        "stale dependency",
    )
    if original_mir:
        require(
            wrapper.digest(archive.with_suffix(".rmeta")) == receipt["metadata"],
            "stale dependency metadata",
        )
    return digest


class Program:
    def __init__(self, stack, root, path, server, *, selector="compiler"):
        self.log = path
        self.published = {}
        env = cargo.delivery.build_env(root / "unused")
        _, _, libs, driver, llvm = service["runtime_paths"](FORK)
        env.update(
            program_env(
                resident.CLIENT if server else "llvm", server, selector=selector
            )
        )
        env.update(
            LD_LIBRARY_PATH=":".join(
                map(str, (libs, driver, llvm, env.get("LD_LIBRARY_PATH", "")))
            )
        )
        self.proc = stack.enter_context(service["process"](root / "pack", env, path))

    def compile(self, folder, cwd, args, cfg, begin):
        (archive,) = [
            Path(a.split("=", 1)[1]) for a in args if a.startswith("rustc_lexer=")
        ]
        proof = folder / "receipt.json"
        original_mir = cfg.get("original_mir")
        metadata = archive.with_suffix(".rmeta")
        if proof.exists():
            receipt = read(proof)
            digest = check_dependency(archive, receipt, original_mir=original_mir)
            self.published[archive] = digest
            if original_mir:
                self.published[metadata] = receipt["metadata"]
        else:
            digest = wrapper.digest(archive)
            require(
                digest == cfg.get("prior_archive") == self.published.get(archive),
                "stale dependency",
            )
            if original_mir:
                require(
                    wrapper.digest(metadata)
                    == cfg.get("prior_metadata")
                    == self.published.get(metadata),
                    "stale dependency metadata",
                )
        ticket = secrets.token_hex(16)
        words = [ticket, cwd, str(FORK), *args, "--sysroot", str(control.SYSROOT)]
        if cfg.get("artifact_clock"):
            words.extend(("-Ztime-passes", "-Ztime-passes-format=json"))
        require(all("\n" not in w and "\0" not in w for w in words), args)
        offset = self.log.stat().st_size
        start = clock()
        self.proc.stdin.write(("\0".join(words) + "\n").encode())
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        end = clock()
        with self.log.open("rb") as f:
            f.seek(offset)
            err = f.read()
        (folder / "program.err").write_bytes(err)
        if line == (ticket + " false\n").encode():
            raise wrapper.CompilerError("consumer", err)
        require(line == (ticket + " true\n").encode(), (line, err[-600:]))
        write(
            folder / "program.json",
            dict(
                archive=digest,
                **({"metadata": self.published[metadata]} if original_mir else {}),
                pid=self.proc.pid,
                ticket=ticket,
                command=words[2:],
                begin_ns=begin,
                start_ns=start,
                end_ns=end,
                backend=cfg["program"],
            ),
        )
        return err


@contextmanager
def session(root, report, label, variants, trace=False, *, pie=None):
    """Charge selected processes at cold startup. Reuse sessions only in steady groups."""
    path = root / label
    path.mkdir()
    stats = report["sessions"][label] = dict(tools=report["tools"])
    devices = sorted({d for p, d, b in variants})
    policies = sorted({p for p, d, b in variants})
    servers, shared, programs = {}, {}, {}
    t = clock()
    with ExitStack() as stack:
        for device in devices:
            srv = resident.Service(
                path / device,
                slots=1,
                executable=root / "shared" / device,
                warm=True,
                trace=trace,
            )
            srv.settings.update(LPB_ATTEMPTS=str(root / "attempts"), LEXER_LOCKED="1")
            if pie:
                srv.pie = True
                srv.settings.update(pie)
            servers[device] = stack.enter_context(srv)
            shared[device] = srv.env["GPU_WHOLE_SOCKET"]
        for p, d, b in variants:
            key = d if b == "native" else b
            if key and key not in programs:
                programs[key] = Program(
                    stack, root, path / (key + ".stderr"), servers.get(key)
                )

        def library(folder, cfg, row):
            return submit(servers[Path(cfg["worker"]).name], folder, cfg, row)

        stats["consumers"] = []

        def compiler(folder, cwd, args, cfg, begin):
            key = (
                Path(cfg["worker"]).name
                if cfg["program"] == "native"
                else cfg["program"]
            )
            stats["consumers"].append(dict(folder=folder.name, key=key, begin_ns=begin))
            return programs[key].compile(folder, cwd, args, cfg, begin)

        driver = stack.enter_context(
            existing["dispatch"](
                root,
                report["config"],
                shared,
                stats,
                logs=path,
                policies=policies,
                submit=library,
                consumer=compiler,
                worker_envs={d: srv.env for d, srv in servers.items()},
            )
        )
        stats.update(
            launch_ns=t,
            startup_ns=clock() - t,
            program_pids={k: p.proc.pid for k, p in programs.items()},
        )
        yield driver, shared, servers, stats
        shutdown = clock()
    stats["shutdown_ns"] = clock() - shutdown
    stats["servers"] = {d: srv.stats for d, srv in servers.items()}
    for device, srv in servers.items():
        events = []
        for line in srv.log.read_text().splitlines():
            if line.startswith(("library ", "request ")):
                events.append((line.split()[0], int(resident.fields(line)["nonce"])))
        expected = []
        for call in stats["driver"]["requests"]:
            d = root / "attempts" / call["folder"]
            cfg = read(d / "config.json")
            if Path(cfg["worker"]).name != device:
                continue
            receipt = read(d / "receipt.json")
            require(receipt["ticket"] == call["ticket"], d)
            expected.append((receipt["begin_ns"], "library", receipt["library_nonce"]))
        for call in stats["consumers"]:
            if call["key"] != device:
                continue
            d = root / "attempts" / call["folder"]
            if not (d / "program.json").exists():
                continue
            (nonce,) = re.findall(
                r"^GPU resident nonce=(\d+)", (d / "program.err").read_text(), re.M
            )
            expected.append((call["begin_ns"], "request", int(nonce)))
        require(
            events == [(k, n) for _, k, n in sorted(expected)]
            and len({n for k, n in events}) == len(events),
            (events, expected),
        )


def attempt(
    root, report, tag, spec=None, state=None, *, measure=False, traps=False, cold=False
):
    options = {}
    if state:
        driver, shared, servers, stats = state
        policy, device, program = spec
        server = servers[device]
        server.check_identity()
        if device == "cpu":
            require(
                not re.search(
                    "cuda|nvidia", Path(f"/proc/{server.pid}/maps").read_text(), re.I
                ),
                "GPU in CPU worker",
            )
        options.update(driver=driver, program=program)
        options["program_env"] = dict(server.env)
        if program:
            options["program_env"].update(
                program_env(resident.CLIENT if program == "native" else "llvm", server)
            )
        mode = policy + "-" + device
    else:
        mode = spec
        shared = None
    require(not (root / "targets" / tag).exists(), tag)
    row = journey.build(
        root,
        cargo,
        dict(report["config"], **options),
        mode,
        tag,
        shared=shared,
        measure=measure,
        traps=traps,
    )
    row["total_ns"] = row["elapsed_ns"] + (stats["startup_ns"] if cold and state else 0)
    if cold and state and report["config"].get("original_mir"):
        row["launch_ns"] = stats["launch_ns"]
        row["total_ns"] = row["start_ns"] + row["elapsed_ns"] - row["launch_ns"]
        require(row["total_ns"] >= row["elapsed_ns"] + stats["startup_ns"], tag)
    folder = root / "attempts" / tag
    if state:
        receipt = row["receipt"]
        hits = [
            resident.fields(x)
            for x in server.log.read_text().splitlines()
            if x.startswith("library ")
        ]
        (hit,) = [h for h in hits if int(h["nonce"]) == receipt["library_nonce"]]
        require(
            hit["tag"] == tag
            and int(hit["typed"]) == (policy == "typed")
            and hit["status"] == "0",
            hit,
        )
        row["library"] = hit
        require(
            receipt["accepted_ns"] // 1000
            <= int(hit["begin"])
            <= int(hit["complete"])
            <= receipt["finished_ns"] // 1000,
            hit,
        )
        require(
            receipt["worker"]["upload_bytes"] == (folder / "input.qin").stat().st_size,
            tag,
        )
        if program:
            details = row["program"] = read(folder / "program.json")
            require(
                details["pid"]
                == stats["program_pids"][device if program == "native" else program],
                details,
            )
            log = (folder / "program.err").read_text()
            receipts = [
                resident.fields(x[4:])
                for x in log.splitlines()
                if x.startswith("GPU receipt ")
            ]
            if program == "native":
                (witness,) = receipts
                require(
                    witness["crate"] == "compiler"
                    and int(witness["pid"]) == details["pid"],
                    witness,
                )
                rows = server.rows()
                physical = row["physical"] = rows[-1]
                resident.verify([physical], log, receipts, expected_flags=31 << 3)
                require(
                    physical["tid"] == int(hit["tid"])
                    and int(hit["complete"])
                    <= details["start_ns"] // 1000
                    <= physical["sent"]
                    <= physical["complete"]
                    <= details["end_ns"] // 1000,
                    physical,
                )
            else:
                require(not receipts and "GPU resident" not in log, log)
    write(folder / "sample.json", row)
    return row


VARIANTS = {
    f"{p}-{d}-{b or 'stock'}": (p, d, b)
    for p in POLICIES
    for d in DEVICES
    for b in (None, "native", "llvm")
    if b != "llvm" or d == "gpu"
}


def screen(root, report, steady=None):
    kind = "steady" if steady else "cold"
    groups = report[kind] = []
    rng = random.Random(124 + int(bool(steady)))
    names = ["stock", "disabled", *VARIANTS]
    for i in range(4):
        rows = {}
        for name in rng.sample(names, len(names)):
            tag = f"{kind}-{i}-{name}"
            spec = VARIANTS.get(name)
            with ExitStack() as stack:
                state = steady
                if spec and not steady:
                    state = stack.enter_context(session(root, report, tag, [spec]))
                rows[name] = attempt(
                    root,
                    report,
                    tag,
                    spec or name,
                    state if spec else None,
                    measure=i > 0,
                    cold=not steady,
                )
        require(
            all(r["output"] == rows["stock"]["output"] for r in rows.values()), kind
        )
        for policy in POLICIES:
            pair = [rows[f"{policy}-{d}-native"] for d in DEVICES]
            for field in ("object", "packet", "archive"):
                require(
                    len(
                        {
                            r["receipt"][field]
                            for k, r in rows.items()
                            if k.startswith(policy)
                        }
                    )
                    == 1,
                    field,
                )
            for field in ("object", "request"):
                require(pair[0]["physical"][field] == pair[1]["physical"][field], field)
        groups.append(rows)
        write(root / "progress.json", report)
    summary = report[kind + "_medians"] = {}
    for name in names:

        def mid(f):
            return median(f(g[name], g) for g in groups[1:])

        m = summary[name] = dict(
            total_ms=mid(lambda r, g: r["total_ns"] / 1e6),
            cargo_ms=mid(lambda r, g: r["cargo_ns"] / 1e6),
            speedup=mid(lambda r, g: g["stock"]["total_ns"] / r["total_ns"]),
            runtime_ratio=mid(
                lambda r, g: r["runtime_median_ns"] / g["stock"]["runtime_median_ns"]
            ),
            gap_ms=mid(lambda r, g: (r["total_ns"] - g["stock"]["total_ns"] / 2) / 1e6),
        )
        if name in VARIANTS:
            m.update(
                lexer_ms=mid(lambda r, g: r["service_ns"] / 1e6),
                library_worker_ms=mid(lambda r, g: r["worker_ns"] / 1e6),
                consumer_to_exit_ms=mid(
                    lambda r, g: (
                        (r["start_ns"] + r["elapsed_ns"] - r["dispatch"]["compiler"])
                        / 1e6
                    )
                ),
            )
        if name.endswith("native"):
            m.update(
                cpu_ratio=mid(
                    lambda r, g: (
                        g[name.replace("-gpu-", "-cpu-")]["total_ns"] / r["total_ns"]
                    )
                ),
                program_worker_ms=mid(
                    lambda r, g: (
                        (r["physical"]["complete"] - r["physical"]["begin"]) / 1e3
                    )
                ),
                before_worker_ms=mid(
                    lambda r, g: (
                        (r["physical"]["sent"] * 1000 - r["program"]["begin_ns"]) / 1e6
                    )
                ),
                after_worker_ms=mid(
                    lambda r, g: (
                        (r["program"]["end_ns"] - r["physical"]["finish"] * 1000) / 1e6
                    )
                ),
            )
        print(
            kind,
            name,
            *(round(m[k], 3) for k in ("total_ms", "speedup", "runtime_ratio")),
            flush=True,
        )


def profile(root, report, policy, *, pie=None):
    import sqlite3

    label = ("linked-" if pie else "trace-") + policy
    spec = (policy, "gpu", "native")
    with session(root, report, label, [spec], trace=True, pie=pie) as state:
        row = attempt(root, report, label + "-gpu", spec, state, traps=not pie)
    path = root / label / "gpu"
    with sqlite3.connect(f"file:{path}/device.sqlite?mode=ro", uri=True) as db:
        ops = db.execute("""SELECT value,gridX,blockX,k.start,k.end,k.contextId,k.streamId
            FROM CUPTI_ACTIVITY_KIND_KERNEL k JOIN StringIds ON shortName=id ORDER BY k.start""").fetchall()
        copies = db.execute("""SELECT copyKind,bytes,start,end,contextId FROM CUPTI_ACTIVITY_KIND_MEMCPY
            ORDER BY start""").fetchall()
    worker = row["receipt"]["worker"]
    names = [k[0] for k in ops]
    write(
        path / "timeline.json",
        dict(
            kernels=ops, copies=copies, trace=wrapper.digest(path / "device.nsys-rep")
        ),
    )
    i = names.index("exportLibrary")
    if report["config"].get("original_mir"):
        runtime = ["runtimeLocals", "runtimeBlocks", "runtimeLayout", "runtimeEncode", "runtimeSeal"]
        require(names[i + 1:i + 1 + len(runtime)] == runtime, names)
        i += len(runtime)
    require(
        len({k[5] for k in ops} | {c[4] for c in copies}) == 1
        and names.index("mirrorSites")
        < i
        < names.index("lower_wide")
        < names.index("plan", names.index("lower_wide"))
        < names.index("write_object")
        < len(names) - 1
        and names[-1] == "publish",
        names,
    )
    dsos = []
    if pie:
        dsos = [(1, Path(pie["PIE_" + key]).stat().st_size) for key in ("STD", "GCC", "LIBC")]
        require(names[names.index("write_object") + 1:] == [
            "selectArchives", "catalogDefinitions", "resolveSymbols", "emitDynamic",
            "copySections", "applyRelocations", "indexFrames", "commitImage", "publish",
        ], names)
    require(
        [c[:2] for c in copies]
        == [
            (1, worker["upload_bytes"]),
            (2, worker["terminal_bytes"]),
            *dsos,
            (1, row["physical"]["upload"] - (24 if pie else 0)),
        ],
        copies,
    )
    require(
        copies[0][3] <= ops[0][3]
        and ops[i][4] <= copies[1][2] <= copies[1][3] <= copies[2][2]
        and copies[-1][3] <= ops[i + 1][3],
        copies,
    )
    return dict(
        lexer_us=sum(k[4] - k[3] for k in ops[: i + 1]) / 1000,
        program_us=sum(k[4] - k[3] for k in ops[i + 1 :]) / 1000,
        kernels=names,
        copies=copies,
        context=ops[0][5],
        row=row,
    )


def experiment(root, report):
    report["traces"] = {p: profile(root, report, p) for p in POLICIES}
    screen(root, report)
    with session(root, report, "persistent", list(VARIANTS.values())) as steady:
        screen(root, report, steady)
    import probes

    report["proof"] = probes.probe(root, report, sys.modules[__name__])
    inputs = control.inputs()
    require(
        inputs == {k: read(root / "identity.json")[k] for k in inputs},
        "compiler inputs changed",
    )


if __name__ == "__main__":
    root, report = setup()
    experiment(root, report)
    write(root / "results.json", report)
