"""One LPB1 Cargo dispatch socket, fresh rustc sessions and resident CUDA."""
from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import runpy
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"lexer-library"))
lib = runpy.run_path(str(HERE.parent/"lexer-library/run.py"))
from inputs import STOCK, FORK, control, require, write
import journey
import wrapper

cargo = lib["cargo"]
service = runpy.run_path(str(HERE.parent/"iterator-driver/service.py"))
clock = time.monotonic_ns


class Driver:
    """Fixed compiler environment. Only one request owns these paths at a time."""
    def __init__(self, stack, root, shared, config, policy, mode, temp, logs, worker_env=None):
        self.base = temp / (policy+"-"+mode)
        self.base.mkdir()
        self.cfg = dict(json.loads(json.dumps(config, default=str)), policy=policy, worker=str(root/"shared"/mode), socket=shared[mode])
        self.procs, self.logs = {}, {}
        self.record = self.base/"stamp"
        self.qin = self.base/"input.qin"
        self.obj = self.base/"native.o"
        self.env = dict(project=wrapper.projection(self.cfg, self.qin),
                        encode=wrapper.publication(self.cfg, self.obj, self.qin, self.record))
        _, _, libs, driver, llvm = service["runtime_paths"](FORK)
        for tag, extra in self.env.items():
            env = cargo.delivery.build_env(root/"unused")
            env.update(extra, LPB_FORK=str(FORK), LPB_WRAPPER=str(root/"client"),
                       LD_LIBRARY_PATH=":".join(map(str,(libs,driver,llvm,env.get("LD_LIBRARY_PATH","")))))
            if tag == "encode" and worker_env:
                # The combined server is the lexer worker. Register its path
                # once through track_service, which also records its digest.
                require(worker_env["GPU_WHOLE_SERVER"] == self.cfg["worker"], mode)
                env.update(worker_env)
            else:
                env["LPB_WORKER"] = self.cfg["worker"]
            log = logs/(self.base.name+"-"+tag+".stderr")
            self.logs[tag] = log
            self.procs[tag] = stack.enter_context(service["process"](root/"pack", env, log))

    def execute(self, folder, receipt, tag, cmd, extra):
        # The injected query must use a separate process as its environment
        # deliberately changes the provider policy of the paired fork.
        if "RUSTC_GPU_ITERATOR_PROBE" in extra:
            return wrapper.run(folder, receipt, tag, cmd, extra)
        start = clock()
        proc = self.procs[tag]
        expected = wrapper.projection(self.cfg, folder/"input.qin") if tag=="project" else (
            wrapper.publication(self.cfg,folder/"native.o",folder/"input.qin",folder/"stamp"))
        require(extra == expected and cmd[0] == str(FORK), tag)
        ticket = receipt["ticket"]
        words = [ticket, receipt["cwd"], *map(str, cmd)]
        require(all("\n" not in w and "\0" not in w for w in words), tag)
        offset = self.logs[tag].stat().st_size
        require(not any(self.base.iterdir()), "uncleared compiler inputs")
        try:
            if tag == "encode":
                for path in (self.qin,self.obj,self.record):
                    shutil.copyfile(folder/path.name,path)
            proc.stdin.write(("\0".join(words)+"\n").encode())
            proc.stdin.flush()
            line = proc.stdout.readline()
            with self.logs[tag].open("rb") as f:
                f.seek(offset)
                err = f.read()
            (folder/(tag+".err")).write_bytes(err)
            require(line in [(ticket+" "+status+"\n").encode() for status in ("true","false")],
                    (line,err[-600:]))
            status = int(line.endswith(b" false\n"))
            if not status and tag == "project":
                shutil.copyfile(self.qin,folder/self.qin.name)
        finally:
            for path in (self.qin,self.obj,self.record):
                path.unlink(missing_ok=True)
        receipt[tag] = dict(pid=proc.pid, command=words[2:], code=status, elapsed_ns=clock()-start,
                            extra=self.env[tag])
        if status:
            raise wrapper.CompilerError(tag, err)
        return subprocess.CompletedProcess(cmd,status,line,err)


@contextmanager
def dispatch(root,config,shared,report, *, policies=None, logs=None, submit=None, consumer=None,
             worker_envs=None):
    start = clock()
    info = json.loads((root/"identity.json").read_text())
    stamps = service["stamp"]
    drivers = {}
    pin = control.CONTROL/"inputs.json"
    files = [pin, root/"client", root/"pack", FORK, STOCK, Path(wrapper.__file__), Path(__file__)]
    for compiler in (FORK, STOCK):
        files.extend((compiler.parents[1]/"lib").glob("librustc_driver*.so"))
    files.extend(p for p in (control.SYSROOT/"lib/rustlib/aarch64-unknown-linux-gnu/lib").iterdir()
                 if p.is_file())
    for name in ("cpu","gpu"):
        worker = root/"shared"/name
        require(wrapper.digest(worker)==info["workers"][name]["sha256"], worker)
        files.append(worker)
    for name, sha in report["tools"].items():
        require(wrapper.digest(root/name)==sha,name)
    state = {p:stamps(p) for p in files}
    calls = []
    with ExitStack() as stack:
        temp = Path(stack.enter_context(tempfile.TemporaryDirectory(dir="/dev/shm")))
        for policy in policies or lib["POLICIES"]:
            for mode in shared:
                drivers[policy,mode] = Driver(stack,root,shared,config,policy,mode,temp,logs or root,
                                              worker_envs[mode] if worker_envs else None)
        server = stack.enter_context(socket.socket(socket.AF_UNIX))
        path = str(temp/"driver.sock")
        server.bind(path)
        server.listen(8)
        server.settimeout(0.1)
        done = threading.Event()

        def request(data):
            folder, cwd, stock, *args = data.decode().split("\0")
            direct = stock == "RUSTC_GPU_INLINE_MIR=1"
            if direct:
                stock = args.pop(0)
            folder = Path(folder)
            name = args[args.index("--crate-name")+1]
            require(stock==str(STOCK) and folder.resolve().parent==root/"attempts" and
                    name in cargo.UNITS,folder)
            begin = clock()
            with (folder/(name+".dispatch")).open("x") as f:
                json.dump(dict(cwd=cwd,command=[stock,*args],begin_ns=begin),f)
            program = name == "compiler" and consumer is not None
            if name != "rustc_lexer" and not program:
                return b"E"
            cfg = json.loads((folder/"config.json").read_text())
            driver = drivers[cfg["policy"],Path(cfg["worker"]).name]
            expected = driver.cfg.copy()
            require(("inline_mir" in cfg) == ("inline_mir" in expected)
                    and cfg.get("inline_mir") is expected.get("inline_mir")
                    and direct == (cfg.get("inline_mir") is True),
                    "stale LRM1 publisher policy")
            if "project" in cfg:
                expected.update(project=str(root/"path/workspace"),
                                lib=str(root/"path/rustc_lexer/src/lib.rs"))
            require(all(cfg[k]==v for k,v in expected.items()) and cfg["driver"]==path and
                    all(stamps(f)==s for f,s in state.items()), "stale compiler generation")
            if program:
                return b"0"+consumer(folder,cwd,args,cfg,begin) if cfg.get("program") else b"E"
            row = dict(begin_ns=begin, ticket=secrets.token_hex(16), cwd=cwd)
            try:
                for i, arg in enumerate(args):
                    if arg.endswith(".rs"):
                        args[i] = str((Path(cwd)/arg).resolve())
                return b"0"+wrapper.deliver(folder,cfg,args,row,execute=driver.execute,submit=submit)
            finally:
                write(folder/"receipt.json",row)
                calls.append(dict(folder=folder.name,ticket=row["ticket"],ok="published_ns" in row))

        def serve():
            while not done.is_set():
                try:
                    sock,_ = server.accept()
                except TimeoutError:
                    continue
                with sock, sock.makefile("rb") as f:
                    sock.settimeout(60)
                    try:
                        reply = request(f.read())
                    except wrapper.CompilerError as error:
                        reply = b"1"+error.diagnostics
                    except Exception:
                        reply = b"1"+traceback.format_exc().encode()
                    sock.sendall(reply)
        thread = threading.Thread(target=serve,daemon=True)
        thread.start()
        report["driver"] = dict(startup_ns=clock()-start,requests=calls,
            processes={d.base.name:{k:v.pid for k,v in d.procs.items()} for d in drivers.values()})
        try:
            yield path
        finally:
            done.set()
            thread.join(5)
            require(not thread.is_alive(),"dispatch thread did not stop")
    require(len(calls)==len(set(r["ticket"] for r in calls)), "duplicate invocation")


def main():
    before = os.sched_getaffinity(0)
    root,_ = lib["resolved"]["derive"]["setup"](HERE,panic="unwind",worker_subdir="shared")
    _,report = lib["resolved"]["declarations"](root)
    os.sched_setaffinity(0,before)
    # Use the same fork for both rustc_driver processes.
    report["tools"] = service["build_tools"](root, {"pack":FORK})
    journey.benchmark(root,cargo,report,dispatch)
    write(root/"results.json",report)


if __name__=="__main__":
    main()
