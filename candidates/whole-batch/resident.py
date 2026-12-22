"""One resident compiler lifecycle. No result or target cache."""
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / n) for n in ("whole-cargo", "unit-streams")]
import graph
from graph import check, control, require, sha

CLIENT = check.WORKER.with_name("whole-client")


def identity():
    digest = control.worker_sources()
    for binary in (CLIENT, check.WORKER):
        require(control.output(binary, "--version") == digest, f"stale {binary}")
    return dict(native=digest, service=sha(check.WORKER.read_bytes()), client=sha(CLIENT.read_bytes()))


def fields(line):
    return dict(x.split("=", 1) for x in line.split()[1:])


def verified_counter(row, request):
    """Keep pass values comparable to the single-shot worker diagnostics."""
    data = dict(row)
    data.pop("extra_bytes", None)
    require(data.pop("nonce") == str(request.get("nonce", 0)) and
            data.pop("request") == request["request"], "counter nonce mismatch")
    return data


def counter_rows(log, mode, requests=None):
    """Bind the entire SSA row to a physical request before comparing runs."""
    rows = []
    expected = None
    if requests is not None:
        native = [r for r in requests if "elf" in r]
        expected = {r["nonce"]: r["request"] for r in native}
        require(len(expected) == len(native), "duplicate counter nonce")
    for line in log.splitlines():
        if not line.startswith(mode.upper() + " ssa "):
            continue
        row = fields(line[4:])
        nonce = int(row.pop("nonce"))
        fingerprint = row.pop("request")
        if expected is None:
            require(nonce == 0, "missing resident counter witnesses")
        else:
            require(expected.pop(nonce, None) == fingerprint, "counter nonce mismatch")
        rows.append(dict(request=int(fingerprint, 16), **{k: int(v) for k, v in row.items()}))
    require(not expected, "missing resident counter rows")
    return rows


class Service:
    """Start timing before Popen. Cold builds may submit during CUDA setup."""

    def __init__(self, path, *, slots=2, mode="live", large=False, warm=False,
                 trace=False, poison=False, sanitizer=None, executable=check.WORKER,
                 experiment_version=None):
        require(not (warm and mode == "deferred"), "deferred startup needs a client")
        self.path = Path(path)
        self.path.mkdir()
        self.executable = Path(executable).resolve()
        if experiment_version is None:
            artifacts = identity()
            self.version = artifacts["native"]
            self.digest = (artifacts["service"] if self.executable == check.WORKER
                           else sha(self.executable.read_bytes()))
        else:
            require(self.executable != check.WORKER and
                    control.output(self.executable, "--version") == experiment_version,
                    "wrong experimental worker")
            self.version = experiment_version
            self.digest = sha(self.executable.read_bytes())
        self.socket = tempfile.TemporaryDirectory(prefix="rust-gpu-", dir="/tmp")
        self.env = {"GPU_WHOLE_SOCKET": self.socket.name + "/compiler"}
        self.settings = dict(self.env)
        self.env.update(GPU_WHOLE_SERVER=str(self.executable), GPU_WHOLE_DIGEST=self.digest)
        if large:
            self.settings["GPU_WHOLE_LARGE"] = "1"
        if poison:
            self.settings["GPU_WHOLE_POISON"] = "1"
        self.warm, self.slots, self.trace = warm, slots, trace
        self.command = [self.executable, "--serve", str(slots), mode]
        if trace:
            self.command[:0] = ["nsys", "profile", "--trace=cuda", "--sample=none",
                                "--cpuctxsw=none", "--export=sqlite", "-o", "device"]
        if sanitizer:
            self.command[:0] = ["compute-sanitizer", "--tool", sanitizer, "--error-exitcode",
                                "42", "--log-file", self.path / "sanitizer.log"]
        self.log = self.path / "service.log"
        self.stats = {}

    def wait_line(self, kind):
        end = time.monotonic() + 90
        while self.proc.poll() is None and time.monotonic() < end:
            for line in self.log.read_text().splitlines():
                if line.startswith(kind + " "):
                    return fields(line)
            time.sleep(.001)
        raise RuntimeError(f"no {kind} from {self.path}")

    def __enter__(self):
        env = dict(check.env_for(self.path), **self.settings)
        with self.log.open("xb") as out, (self.path / "stderr").open("xb") as err:
            self.start = time.monotonic_ns()
            self.proc = subprocess.Popen(self.command, cwd=self.path, env=env, stdout=out,
                                         stderr=err, start_new_session=True)
        try:
            row = self.wait_line("listening")
            self.pid = int(row["pid"])
            self.fd = os.pidfd_open(self.pid)
            require(row["version"] == self.version,
                    "wrong compiler process")
            self.check_identity()
            self.stats["listen_ns"] = time.monotonic_ns() - self.start
            if self.warm:
                self.wait_line("ready")
                self.stats["startup_ns"] = time.monotonic_ns() - self.start
            return self
        except BaseException:
            self.abort()
            raise

    def check_identity(self):
        # Also call immediately before reusing a target. Cargo may launch no
        # rustc on a no-op, so the socket client alone cannot detect this.
        actual = Path(f"/proc/{self.pid}/exe")
        require(actual.samefile(self.executable) and sha(actual.read_bytes()) == self.digest,
                "resident compiler replaced")

    def abort(self):
        if self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait()
        if hasattr(self,"fd"):
            os.close(self.fd)
        self.socket.cleanup()

    def __exit__(self, exc_type, *_):
        begin = time.monotonic_ns()
        try:
            require(self.proc.poll() is None,
                    "resident compiler exited prematurely")
            signal.pidfd_send_signal(self.fd, signal.SIGTERM)
            _, status, usage = os.wait4(self.proc.pid, 0)
            end = time.monotonic_ns()
            self.proc.returncode = os.waitstatus_to_exitcode(status)
            require(self.proc.returncode == 0, f"bad shutdown {self.proc.returncode} in {self.path}")
            require(not Path(self.env["GPU_WHOLE_SOCKET"]).exists(), "socket not unlinked")
            lines = self.log.read_text().splitlines()
            if "idle mode=deferred" in lines:
                require(not self.rows() and not any(l.startswith(("ready ", "startup ")) for l in lines),
                        "unexpected work on idle service")
                ready = dict(mode="deferred", idle=True)
            else:
                ready, = [fields(line) for line in lines if line.startswith("ready ")]
                startup, = [fields(line) for line in lines if line.startswith("startup ")]
                ready.update({k: int(v) for k, v in startup.items()})
            self.stats.update(ready, elapsed_ns=end - self.start, shutdown_ns=end - begin,
                              maxrss_kib=usage.ru_maxrss, user_s=usage.ru_utime,
                              system_s=usage.ru_stime, pid=self.pid)
            (self.path / "stats.json").write_text(json.dumps(self.stats))
            if exc_type is None:
                rows = self.rows()
                require(len(set(r["nonce"] for r in rows)) == len(rows), "repeated nonce")
        finally:
            self.abort()

    def completed(self, count):
        """Wait outside timing for the service to flush replies already received."""
        end = time.monotonic() + 5
        while time.monotonic() < end:
            rows = self.rows()
            if len(rows) >= count:
                require(len(rows) == count, "unexpected extra service requests")
                return rows
            time.sleep(.001)
        raise RuntimeError(f"service did not flush {count} receipts")

    def rows(self):
        lines = [fields(x) for x in self.log.read_text().splitlines(keepends=True)
                 if x.startswith("request ") and x.endswith("\n")]
        for row in lines:
            for k, v in row.items():
                if k not in ("magic", "request", "object", "interface"):
                    row[k] = int(v)
            require(row["ok"] and 0 <= row["slot"] < self.slots, row)
            row["queue_us"] = row["accepted"] - row["sent"] + row["begin"] - row["received"]
        return lines


def verify(rows, stderr, receipts, *, expected_flags=0):
    """Match physical requests to fresh compiler invocations and archive receipts."""
    nonces = re.findall(r"^GPU resident nonce=(\d+) bytes=(\d+)$", stderr, re.M)
    require(len(nonces) == len(receipts) == len(rows) and
            sorted((int(n), int(s)) for n, s in nonces) ==
            sorted((r["nonce"], r["elf"]+16) for r in rows), "physical request mismatch")
    require(Counter((r["request"], r["object"]) for r in receipts) ==
            Counter((r["request"], r["object"]) for r in rows), "resident object mismatch")
    require(all(r["flags"] == expected_flags for r in rows), "unexpected worker settings")
