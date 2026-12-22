"""Timestamp Cargo's JSON lines on arrival in diagnostic runs only."""

from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import threading
import time


def timed_cargo(folder, command, env, cwd):
    def collect(stream):
        return [(time.monotonic_ns(), line) for line in stream]

    with (
        ThreadPoolExecutor(max_workers=2) as pool,
        subprocess.Popen(
            command, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        ) as proc,
    ):
        # Drain both pipes, including large diagnostics, while the main thread
        # enforces the same timeout as the uninstrumented build.
        out = pool.submit(collect, proc.stdout)
        errors = pool.submit(proc.stderr.read)
        watchdog = threading.Timer(100, proc.kill)
        watchdog.start()
        try:
            proc.wait()
            end = time.monotonic_ns()
        finally:
            watchdog.cancel()
            watchdog.join()
        lines, err = out.result(), errors.result()
    (folder / "arrivals.json").write_text(json.dumps([t for t, _ in lines]))
    return subprocess.CompletedProcess(
        command, proc.returncode, b"".join(line for _, line in lines), err
    ), end
