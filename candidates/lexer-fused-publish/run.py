"""Time one fresh release rlib, including host projection and publication."""

from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import select
import shutil
import socket
from statistics import median
import struct
import subprocess
import tempfile
import time
from time import monotonic_ns as now

HERE = Path(__file__).resolve().parent
suite = runpy.run_path(str(HERE.parent / "lexer-publish/run.py"))
test = suite["test"]
lib = test["lib"]
queries = runpy.run_path(str(HERE.parent / "lexer-session/queries.py"))
from inputs import ENV, FORK, STOCK, control, invoke, require, sha, write  # noqa: E402

RUNS = control.ROOT / "runs"
XID = "libunicode_xid-33603db2063dde46.rlib"
XID_SHA = "823b21072b527f87779ffea6886367bf9cbce6a8d3ace68016394fc6d93f2569"
TRAILER_SHA = "cee017c4bd229eeae5111e39339b510aa3dcd20f0b4cdc26bb9000d74e437a4f"
MODES = ("stock", "cpu", "prior", "warp")


@contextmanager
def pressure(root):
    with (
        (root / "gpu.csv").open("w") as stream,
        subprocess.Popen(
            [
                "taskset",
                "-c",
                "5",
                "stdbuf",
                "-oL",
                "nvidia-smi",
                "--loop-ms=200",
                "--query-gpu=timestamp,utilization.gpu,clocks.sm,temperature.gpu,power.draw",
                "--format=csv,nounits",
            ],
            stdout=stream,
        ) as monitor,
    ):
        try:
            yield
        finally:
            monitor.terminate()
            monitor.wait()
    require(len((root / "gpu.csv").read_text().splitlines()) > 2, "GPU monitor failed")


def sources(root):
    # Frozen inputs from E-46c6e225 and E-48435c59. Reproject every time.
    deps = RUNS / "replay-c7b844e03c/runs/graph-resident-b8wvno1e/targets"
    dep = root / XID
    shutil.copyfile(deps / "prime-warm-1-0-gpu-dataflow/release/deps" / XID, dep)
    require(sha(dep.read_bytes()) == XID_SHA, dep)
    old = RUNS / "lexer-publish-w1luht5d"
    trailer = (old / "original/resolved/input.qin").read_bytes()[-144:]
    require(sha(trailer) == TRAILER_SHA, "declaration trailer")
    for case, digest in (
        (
            "original",
            "e75190c347bd8574d145e120cf3f56abe83f86639e85c80d7b4f84dab540d0b8",
        ),
        ("edited", "8da38412c8d55ba2c87d0382c29a99acc4bfbad3e09295898138f27be019f0a3"),
    ):
        dest = root / case
        dest.mkdir()
        for name, expected in (
            ("lib.rs", digest),
            (
                "cursor.rs",
                "8c442ec1f16870c013f170f8a4967a011c86ac5a75cefc23127726b36a848f51",
            ),
            (
                "unescape.rs",
                "a782961eacfa5daf4f8cbd18a82fc33cd9fae2caca6363e5bedbc78acd8f1ae1",
            ),
        ):
            shutil.copyfile(old / case / "src" / name, dest / name)
            require(sha((dest / name).read_bytes()) == expected, name)
    return trailer


@contextmanager
def worker(binary, log, stats):
    start = now()
    with (
        log.open("wb") as err,
        subprocess.Popen(
            [binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, env=ENV
        ) as process,
    ):
        try:
            require(process.stdout.readline() == b"ready\n", log)
            stats.update(
                ready_ns=now() - start, pid=process.pid, binary=sha(binary.read_bytes())
            )
            require(os.sched_getaffinity(process.pid) == {6}, process.pid)
            yield process
        finally:
            stop = now()
            process.stdin.close()
            stats["status"] = process.wait()
            stats["close_ns"] = now() - stop
            require(stats["status"] == 0, log)


def exchange(listener, compiler, service, packet, obj, trailer, stale):
    # Wait for the actual rustc child. Reject cross-session connections.
    with os.fdopen(os.pidfd_open(compiler.pid), "rb", buffering=0) as done:
        ready, _, _ = select.select([listener, done], [], [], 30)
        require(ready == [listener], ("projection failed", compiler.pid, packet))
    with listener.accept()[0] as child:
        pid, uid, _ = struct.unpack(
            "3i", child.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
        )
        require(
            pid == compiler.pid and uid == os.getuid() and child.recv(1) == b"Q", pid
        )
        projected = now()
        with packet.open("ab") as out:
            out.write(trailer)
        service.stdin.write(f"resolved\n{packet}\n{obj}\n".encode())
        service.stdin.flush()
        data = json.loads(service.stdout.readline())
        require(
            data["error"] == 0
            and data["output_bytes"] == obj.stat().st_size
            and data["upload_bytes"] == packet.stat().st_size
            and len(data["samples_us"]) == 1,
            data,
        )
        if stale:
            data["before_swap"] = sha(obj.read_bytes())
            shutil.copyfile(stale, obj)
            require(sha(obj.read_bytes()) != data["before_swap"], "ineffective swap")
        child.sendall(b"R")
        return projected, now(), data


def trial(root, case, folder, service, trailer, audit=False, stale=None):
    folder.mkdir()
    source = root / case / "lib.rs"
    packet = folder / "input.qin"
    obj = folder / "native.o"
    stamp = folder / "stamp"
    args = [
        FORK if service else STOCK,
        source,
        "--crate-name=rustc_lexer",
        "--edition=2018",
        "-Copt-level=3",
        "-Ccodegen-units=1",
        "-Cpanic=unwind",
        "-Cembed-bitcode=no",
        "--cap-lints=allow",
        "--extern",
        f"unicode_xid={root / XID}",
        "--crate-type=rlib",
        "--sysroot",
        control.SYSROOT,
        "-Zmetadata-crate-hash",
        "-Zvalidate-mir",
        "--out-dir",
        folder,
        "--emit=metadata,link",
    ]
    row = {}
    with (
        tempfile.TemporaryDirectory(dir="/tmp") as tmp,
        socket.socket(socket.AF_UNIX) as listener,
        (folder / "encode.err").open("wb") as log,
    ):
        env = dict(ENV)
        row["start_unix_ns"] = time.time_ns()
        start = now()
        if service:
            path = str(Path(tmp) / "session")
            listener.bind(path)
            listener.listen(1)
            stamp.write_text(lib["wrapper"].stamp(source))
            env.update(
                lib["wrapper"].publication(
                    dict(policy="resolved", pin=control.PIN[:9]), obj, packet, stamp
                )
            )
            env.update(
                RUSTC_GPU_INTERN="1",
                RUSTC_GPU_EXPORT="1",
                RUSTC_GPU_GRAPH_XID="1",
                RUSTC_GPU_LIBRARY="resolved",
                RUSTC_GPU_LEXER_SESSION="1",
                RUSTC_GPU_QUERY_IMPORT="unicode_xid",
                RUSTC_GPU_QUERY_DECLS="1",
                RUSTC_GPU_QUERY_CANONICAL="1",
                RUSTC_GPU_SESSION_SOCKET=path,
                RUSTC_GPU_INLINE_MIR="specialize",
                RUSTC_GPU_ATTRIBUTES="1",
            )
            if audit:
                env["RUSTC_GPU_SESSION_AUDIT"] = "1"
        with subprocess.Popen(
            args, env=env, stderr=log, stdout=subprocess.DEVNULL
        ) as compiler:
            if service:
                try:
                    projected, resumed, record = exchange(
                        listener, compiler, service, packet, obj, trailer, stale
                    )
                except BaseException:
                    if compiler.poll() is None:
                        compiler.kill()
                    raise
            status = compiler.wait()
            end = now()
        require(status == int(bool(stale)), (folder, status))
    row.update(wall_ns=end - start, cmd=args, pid=compiler.pid)
    archive = folder / "librustc_lexer.rlib"
    meta = folder / "librustc_lexer.rmeta"
    if stale:
        require(
            not archive.exists()
            and not meta.exists()
            and "LPB1 stale input" in (folder / "encode.err").read_text(),
            folder,
        )
        row.update(worker=record, status=status, swapped=sha(obj.read_bytes()))
        write(folder / "trial.json", row)
        return row
    row.update(archive=sha(archive.read_bytes()), metadata=sha(meta.read_bytes()))
    if service:
        raw = obj.read_bytes()
        member = subprocess.check_output(
            ["ar", "p", archive, "rustc_lexer.resident_gpu.rcgu.o"]
        )
        image = test["Located"](raw)
        require(
            image.elf == member
            and sum(x.op >= 23 for b in image.bodies.values() for x in b.code.values())
            == 41,
            folder,
        )
        text = (folder / "encode.err").read_text()
        require(
            "GPU LRM1 admitted=35 scalar=9 allocations=53" in text
            and "GPU graph unicode_xid=" in text
            and "mentions=107 guards=0" in text,
            folder,
        )
        row.update(
            projection_ns=projected - start,
            exchange_ns=resumed - projected,
            finish_ns=end - resumed,
            worker=record,
            worker_pid=service.pid,
            packet=sha(packet.read_bytes()),
            obj=sha(raw),
            timings_us={k: int(v) for k, v in re.findall(r"(\w+)_us=(\d+)", text)},
        )
        if audit:
            write(
                folder / "rustc_lexer.json",
                dict(
                    native=dict(
                        starts=[
                            dict(
                                tag="session", pid=compiler.pid, elapsed_ns=end - start
                            )
                        ]
                    )
                ),
            )
            row["audit"] = queries["read"](folder, True)[1]
    write(folder / "trial.json", row)
    return row


def validate(root, case, rows):
    # Each candidate must publish the same file on every attempt. Freeze the
    # measured outputs before choosing a new consumer's const substitution.
    for key in ("packet", "obj", "archive", "metadata"):
        require(len({r[m][key] for r in rows for m in MODES[1:]}) == 1, (case, key))
    for key in ("archive", "metadata"):
        require(len({r["stock"][key] for r in rows}) == 1, (case, key))
    base = root / case
    client = HERE.parent / "lexer-library/client.rs"
    edited = base / "changed.rs"
    count = 12 + secrets.randbelow(32)
    edited.write_text(
        client.read_text()
        .replace("collect::<11>", f"collect::<{count}>")
        .replace(
            "fn main() {",
            r"""fn main() {
    println!("space {}", is_whitespace('\u{2029}'));""",
        )
    )
    outputs = {}
    for mode in MODES:
        folder = base / f"9-{mode}"
        archive = folder / "librustc_lexer.rlib"
        meta = archive.with_suffix(".rmeta")
        for name, src in (("original", client), ("changed", edited)):
            args = [
                STOCK,
                *lib["module"]["PROFILE"],
                src,
                "-L",
                f"dependency={root}",
                "--extern",
            ]
            invoke(
                folder,
                name + "-check",
                [
                    *args,
                    f"rustc_lexer={meta}",
                    "--emit=metadata",
                    "-o",
                    folder / (name + ".rmeta"),
                ],
            )
            invoke(
                folder,
                name + "-link",
                [*args, f"rustc_lexer={archive}", "-o", folder / name],
            )
            invoke(folder, name, [folder / name])
            text = (folder / (name + ".out")).read_text()
            require(text and outputs.setdefault(name, text) == text, folder)
        require(
            sha(archive.read_bytes()) == rows[-1][mode]["archive"]
            and sha(meta.read_bytes()) == rows[-1][mode]["metadata"],
            folder,
        )
    require(
        outputs["changed"].splitlines()[0]
        == "space " + ("true" if case == "original" else "false"),
        case,
    )
    return dict(count=count, outputs={k: sha(v.encode()) for k, v in outputs.items()})


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix=HERE.name + "-", dir=RUNS))
    print(root, flush=True)
    trailer = sources(root)
    for mode, filename in (("warp", "worker.cu"), ("prior", "prior.cu")):
        folder = root / mode
        folder.mkdir()
        info[mode] = lib["lower"].compile_workers(folder, HERE / filename)
    write(root / "identity.json", info)
    os.sched_setaffinity(0, {6})
    report = {"startup": {}}
    with pressure(root), ExitStack() as stack:
        services = {"stock": None}
        for mode in MODES[1:]:
            path = root / ("warp/cpu" if mode == "cpu" else mode + "/gpu")
            service = stack.enter_context(
                worker(
                    path, root / (mode + ".err"), report["startup"].setdefault(mode, {})
                )
            )
            build, device = path.relative_to(root).parts
            require(
                report["startup"][mode]["binary"] == info[build][device]["sha256"], mode
            )
            services[mode] = service
        for case in test["CASES"]:
            base = root / case
            data = report[case] = dict(audits={}, rows=[])
            for mode in MODES:
                data["audits"][mode] = trial(
                    root, case, base / ("audit-" + mode), services[mode], trailer, True
                )
            # Reverse each adjacent pair of orders, rotating the first arm.
            rows = data["rows"]
            for i in range(10):
                j = i // 2 % 4
                order = MODES[j:] + MODES[:j]
                if i % 2:
                    order = order[::-1]
                rows.append(
                    {
                        m: trial(root, case, base / f"{i}-{m}", services[m], trailer)
                        for m in order
                    }
                )
                write(root / "partial.json", report)
            for mode in MODES[1:]:
                for key in ("packet", "obj", "archive", "metadata"):
                    require(
                        data["audits"][mode][key] == rows[0][mode][key],
                        (case, mode, key),
                    )
            data["clients"] = validate(root, case, rows)
            data["wall_ms"] = {
                m: median(r[m]["wall_ns"] for r in rows) / 1e6 for m in MODES
            }
            data["paired_ratio"] = {
                m: median(r["warp"]["wall_ns"] / r[m]["wall_ns"] for r in rows)
                for m in MODES[:-1]
            }
            print(case, data["wall_ms"], data["paired_ratio"], flush=True)
        report["stale"] = trial(
            root,
            "edited",
            root / "crossed",
            services["warp"],
            trailer,
            stale=root / "original/9-warp/native.o",
        )
        report["retry"] = trial(
            root, "edited", root / "retry", services["warp"], trailer
        )
        for key in ("packet", "obj", "archive", "metadata"):
            require(
                report["retry"][key] == report["edited"]["rows"][0]["warp"][key], key
            )
    require(sha((root / XID).read_bytes()) == XID_SHA, "dependency drift")
    require(
        report["original"]["rows"][0]["warp"]["obj"]
        != report["edited"]["rows"][0]["warp"]["obj"],
        "stale edit",
    )
    write(root / "results.json", report)
    print(root / "results.json")


if __name__ == "__main__":
    main()
