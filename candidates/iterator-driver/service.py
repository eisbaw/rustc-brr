"""Fresh compilation sessions behind a local, serial, trusted Cargo socket."""
import contextlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import traceback

HERE = Path(__file__).resolve().parent


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE.parent / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cargo = load("iterator_cargo", "iterator-cargo/run.py")
wrapper = load("delivery_wrapper", "lexer-delivery/wrapper.py")
from inputs import STOCK, FORK, control, invoke, require, sha, write

clock = time.monotonic_ns
COMPILERS = {"pack": FORK, "encode": STOCK}


def runtime_paths(rustc):
    build = rustc.parents[2]
    base = build / "stage0-sysroot"
    libs = base / "lib/rustlib/aarch64-unknown-linux-gnu/lib"
    driver = rustc.parents[1] / "lib"
    llvm = build / "ci-llvm/lib"
    return build / "stage0/bin/rustc", base, libs, driver, llvm


def build_tools(root, compilers=COMPILERS):
    # Link the two rustc_private clients with their own compiler builds.
    result = {}
    for tag, compiler in compilers.items():
        cc, base, _, driver, llvm = runtime_paths(compiler)
        path = root / tag
        invoke(root, "build-" + tag,
               [cc, "--sysroot", base, "--edition=2024", "-O", HERE / "compiler.rs",
                "-L", driver, "-L", llvm, "-o", path], extra={"RUSTC_BOOTSTRAP": "1"})
        result[tag] = sha(path.read_bytes())
    invoke(root, "build-client", ["rustc", "--edition=2021", "-O",
                                  HERE / "client.rs", "-o", root / "client"])
    result["client"] = sha((root / "client").read_bytes())
    return result


@contextlib.contextmanager
def process(path, env, log):
    with log.open("xb") as err:
        proc = subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=err, env=env)
        try:
            require(proc.stdout.readline() == b"ready\n", (path, log.read_bytes()[-2000:]))
            yield proc
        finally:
            proc.stdin.close()
            try:
                status = proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise
            proc.stdout.close()
            require(status == 0, (path, status, log.read_bytes()[-2000:]))


def stamp(path):
    s = path.stat()
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


class Service:
    def __init__(self, root, mode, config, stack, info):
        self.root, self.mode = root, mode
        self.temp = Path(stack.enter_context(tempfile.TemporaryDirectory(dir="/dev/shm")))
        self.image = self.temp / "input.qin"
        self.worker = root / "shared" / mode
        self.sock = str(self.temp / "driver.sock")
        self.procs, self.logs = {}, {}
        self.config = dict(json.loads(json.dumps(config, default=str)), driver_socket=self.sock, driver_client=str(root / "client"))
        self.env = wrapper.projection_env(config, self.image)
        self.xid = cargo.delivery.xid_env(config["xid"])
        self.requests = []
        self.pin = control.CONTROL / "inputs.json"
        files = [self.worker, root / "client", self.pin, *COMPILERS.values()]
        for tag, path in COMPILERS.items():
            driver = path.parents[1] / "lib"
            lib, = driver.glob("librustc_driver*.so")
            files.extend([root / tag, lib])
        rustlib = control.SYSROOT / "lib/rustlib/aarch64-unknown-linux-gnu/lib"
        files.extend(p for p in rustlib.iterdir() if p.is_file())
        self.stamps = {p: stamp(p) for p in files}
        self.binding = dict(pin=sha(self.pin.read_bytes()), mode=mode, tools=info["tools"],
                            sysroot=info["sysroot_sha256"], fork=info["candidate"]["sha256"],
                            stock=info["rustc_sha256"], worker=info["workers"]["shared"][mode]["sha256"])
        if "declarations" in config:
            self.binding["declarations"] = config["declarations"]
        for name, digest in info["tools"].items():
            require(sha((root / name).read_bytes()) == digest, ("wrong driver", name))
        require(sha(self.worker.read_bytes()) == self.binding["worker"], "wrong worker")
        self.key = sha(json.dumps(self.binding, sort_keys=True).encode())
        self.config["generation"] = self.key
        base = cargo.delivery.build_env(root / "unused")
        for tag, path in {**COMPILERS, "worker": self.worker}.items():
            env = base.copy()
            exe = self.worker
            if tag == "worker":
                env.update(self.xid)
            else:
                exe = root / tag
                _, _, libs, driver, llvm = runtime_paths(path)
                env["LD_LIBRARY_PATH"] = ":".join(map(str, (libs, driver, llvm, env.get("LD_LIBRARY_PATH", ""))))
                if tag == "pack":
                    env.update(self.env)
            log = root / (mode + "-" + tag + ".stderr")
            self.logs[tag] = log
            self.procs[tag] = stack.enter_context(process(exe, env, log))

    def verify(self, cfg):
        require(cfg["generation"] == self.key and all(stamp(p) == s for p, s in self.stamps.items())
                and sha(self.pin.read_bytes()) == self.binding["pin"], "stale driver service")
        for k in ("stock", "fork", "sysroot", "xid", "pin", "dep"):
            require(cfg[k] == self.config[k], ("unexpected compiler binding", k))
        require(cfg.get("declarations") == self.binding.get("declarations"),
                "unexpected compiler binding for declarations")
        require(Path(cfg["worker"]) == self.worker, "wrong backend")

    def invoke(self, folder, receipt, tag, cmd, extra):
        proc, log = self.procs[tag], self.logs[tag]
        offset = log.stat().st_size
        ticket = receipt["ticket"]
        receipt.setdefault("processes", {})[tag] = proc.pid
        if tag == "worker":
            require(cmd == [str(self.worker), str(self.image), str(folder / "output.o"), "1"]
                    and extra == dict(self.xid, LEXER_NONCE=receipt["nonce"]), cmd)
            words = [receipt["nonce"], *cmd[1:3]]
            request = "\n".join(words)
            receipt["request"] = sha((self.key + ticket + words[0] + receipt["image_sha256"]).encode())
        else:
            require(cmd[0] == str(COMPILERS[tag]), cmd)
            if tag == "pack":
                require(extra == self.env, extra)
            else:
                cmd.extend(["--sysroot", str(control.SYSROOT)])
            words = [ticket, receipt["cwd"], *cmd]
            request = "\0".join(words)
        require(not any("\n" in word or "\0" in word for word in words), "invalid driver argument")
        proc.stdin.write(request.encode() + b"\n")
        proc.stdin.flush()
        line = proc.stdout.readline()
        with log.open("rb") as f:
            f.seek(offset)
            err = f.read()
        if tag == "worker":
            status = int(bool(json.loads(line)["error"]))
        else:
            require(line in [(ticket + " " + s + "\n").encode() for s in ("true", "false")],
                    (tag, line[:300], err[-1500:]))
            status = int(line.endswith(b" false\n"))
        return subprocess.CompletedProcess(cmd, status, line, err)

    def serve(self, data):
        folder, cwd, stock, *args = data.decode().split("\0")
        folder = Path(folder)
        require(folder.resolve().parent == self.root / "attempts" and stock == str(STOCK), folder)
        name = args[args.index("--crate-name") + 1]
        require(name in cargo.UNITS, name)
        begin = clock()
        with (folder / (name + ".dispatch")).open("x") as f:
            json.dump(dict(cwd=cwd, command=[stock, *args], begin_ns=begin), f)
        if name != "rustc_lexer":
            return b"E"
        cfg = json.loads((folder / "config.json").read_text())
        receipt = dict(commands={}, env={}, published=False, ticket=secrets.token_hex(16),
                       generation=self.key, cwd=cwd, begin_ns=begin)
        try:
            self.verify(cfg)
            require(not self.image.exists(), "stale projection")
            for i, value in enumerate(args):
                if value.endswith(".rs"):
                    args[i] = str((Path(cwd) / value).resolve())
            notifications = wrapper.deliver(folder, dict(cfg, driver=self), args, receipt)
            receipt["published"] = True
            return b"0" + notifications
        except wrapper.CommandFailed as err:
            return b"1" + err.diagnostics + str(err).encode() + b"\n"
        finally:
            if self.image.exists():
                shutil.copyfile(self.image, folder / "input.qin")
                self.image.unlink()
            receipt["total_ns"] = clock() - begin
            write(folder / "receipt.json", receipt)
            self.requests.append(dict(tag=folder.name, ticket=receipt["ticket"],
                                      published=receipt["published"], ns=receipt["total_ns"]))


@contextlib.contextmanager
def session(root, mode, config, info, report):
    start = clock()
    with contextlib.ExitStack() as stack:
        driver = Service(root, mode, config, stack, info)
        server = stack.enter_context(socket.socket(socket.AF_UNIX))
        server.bind(driver.sock)
        server.listen(8)
        server.settimeout(0.1)
        done = threading.Event()

        def dispatch():
            while not done.is_set():
                try:
                    sock, _ = server.accept()
                except TimeoutError:
                    continue
                with sock, sock.makefile("rb") as f:
                    sock.settimeout(60)
                    try:
                        reply = driver.serve(f.read())
                    except Exception:
                        reply = b"1" + traceback.format_exc().encode()
                    sock.sendall(reply)
        thread = threading.Thread(target=dispatch, daemon=True)
        thread.start()
        report.update(startup_ns=clock()-start, generation=driver.key, binding=driver.binding,
                      processes={k: p.pid for k, p in driver.procs.items()}, requests=driver.requests)
        try:
            yield driver
        finally:
            end = clock()
            done.set()
            thread.join(5)
            require(not thread.is_alive(), "driver did not stop")
    report["shutdown_ns"] = clock() - end
