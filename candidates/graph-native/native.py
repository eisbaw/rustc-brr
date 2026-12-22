"""One private host compiler image per native worker. Never load a target crate in the parent."""

from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parents[1] / "runs/graph-native"
CLIENT = TOOLS / "release/graph-client"
SERVER = TOOLS / "preload"


def paths(g):
    build = g.p.FORK.parents[2]
    base = build / "stage0-sysroot"
    libs = base / "lib/rustlib/aarch64-unknown-linux-gnu/lib"
    driver = g.p.FORK.parents[1] / "lib"
    return build / "stage0/bin/rustc", base, libs, driver, build / "ci-llvm/lib"


def build_tools(g, root, report):
    cc, base, libs, driver, llvm = paths(g)
    TOOLS.mkdir(exist_ok=True)
    (rlib,) = libs.glob("liblibc-*.rlib")
    subprocess.run(
        [
            cc,
            "--sysroot",
            base,
            "--edition=2024",
            "-O",
            HERE / "server.rs",
            "--extern",
            "libc=" + str(rlib.with_suffix(".rmeta")),
            "-L",
            driver,
            "-L",
            llvm,
            "-o",
            SERVER,
        ],
        env=dict(os.environ, RUSTC_BOOTSTRAP="1"),
        check=True,
    )
    subprocess.run(
        [
            "cargo",
            "build",
            "--manifest-path",
            HERE / "Cargo.toml",
            "--locked",
            "--offline",
            "--release",
            "--target-dir",
            TOOLS,
        ],
        check=True,
    )
    (lib,) = driver.glob("librustc_driver*.so")
    files = [
        CLIENT,
        SERVER,
        lib,
        cc,
        g.p.FORK,
        HERE.parent / "lexer-session/exchange.rs",
        *[HERE / f for f in ("server.rs", "client.rs", "Cargo.toml", "Cargo.lock")],
    ]
    report["native_tools"] = {
        str(f): dict(bytes=f.stat().st_size, sha256=g.p.wrapper.digest(f))
        for f in files
    }
    g.write(root / "native.json", report["native_tools"])


@contextmanager
def service(g, root, report, label, dev, *, base=None):
    with (
        base if base is not None else g.service(root, report, label, dev) as srv,
        tempfile.TemporaryDirectory() as tmp,
    ):
        _, _, libs, driver, llvm = paths(g)
        socket = Path(tmp) / "compiler"
        env = dict(
            os.environ,
            LD_LIBRARY_PATH=":".join(
                map(str, (libs, driver, llvm, os.environ.get("LD_LIBRARY_PATH", "")))
            ),
        )
        with (srv.path / "compiler.err").open("xb") as err:
            start = g.clock()
            proc = subprocess.Popen(
                [SERVER, socket],
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=err,
            )
            srv.native_stats = {}
            try:
                g.require(
                    proc.stdout.readline() == b"ready\n",
                    (srv.path / "compiler.err").read_text(),
                )
                maps = Path(f"/proc/{proc.pid}/maps").read_text()
                (lib,) = driver.glob("librustc_driver*.so")
                g.require(
                    any(
                        Path(line.split()[-1]).samefile(lib)
                        for line in maps.splitlines()
                        if lib.name in line
                    )
                    and Path(f"/proc/{proc.pid}/exe").samefile(SERVER),
                    label,
                )
                srv.native_env = dict(
                    NATIVE_SOCKET=str(socket),
                    NATIVE_PID=str(proc.pid),
                    RUSTC_WRAPPER=str(CLIENT),
                    LPB_WRAPPER=str(CLIENT),
                )
                srv.native_stats = dict(
                    server_pid=proc.pid, startup_ns=g.clock() - start, driver=str(lib)
                )
                yield srv
            finally:
                end = g.clock()
                proc.stdin.close()
                proc.stdout.close()
                try:
                    code = proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    raise
                g.require(code == 0, (srv.path / "compiler.err").read_text())
                srv.native_stats["shutdown_ns"] = g.clock() - end
                srv.stats["compiler"] = srv.native_stats


def controls(g, root, report):
    import isolation

    return isolation.run(g, root, report, service)
