#!/usr/bin/env python3
"""Cargo RUSTC_WRAPPER. Never ask a host backend to fill in a missing result."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def main(stock, *args):
    folder = Path(os.environ["JOURNEY_ATTEMPT"])
    config = json.loads((folder / "config.json").read_text())
    if stock != config["stock"]:
        raise RuntimeError(f"unexpected Cargo compiler {stock}")
    if "--crate-name" not in args or "--out-dir" not in args:
        os.execv(stock, [stock, *args])  # Cargo probes, including target flags.
    name = args[args.index("--crate-name") + 1]
    command = [stock, *args]
    extra = {}
    if name == "rustc_lexer":
        qin = folder / "input.qin"
        command = [config["fork"], *args, "--sysroot", config["sysroot"]]
        extra = dict(RUSTC_GPU_QUERY_INPUT=str(qin), RUSTC_GPU_QUERY_IMPORT="unicode_xid",
                     RUSTC_GPU_SOURCE_ABI=config["pin"])
        extra[config["policy"]] = "1"
        if config["fault"]:
            extra["RUSTC_GPU_QUERY_FAULT"] = config["fault"]

    # Exclusive per-attempt receipts catch duplicate invocations even on errors.
    with (folder / f"{name}.dispatch").open("x") as log:
        json.dump(dict(cwd=os.getcwd(), command=command, extra=extra), log)
    if name != "rustc_lexer":
        os.execv(stock, command)

    begin = time.monotonic_ns()
    # Keep Cargo's inherited jobserver descriptors available to rustc.
    driver = subprocess.run(command, env={**os.environ, **extra}, close_fds=False, timeout=60)
    packed = time.monotonic_ns()
    if driver.returncode:
        return driver.returncode
    worker = [config["worker"], config["device"], str(qin)]
    if config["diagnostic"]:
        worker.append(str(folder / "output.facts"))
    worker.append(str(folder / "output.o"))
    result = subprocess.run(worker, capture_output=True, timeout=60)
    end = time.monotonic_ns()
    (folder / "worker.out").write_bytes(result.stdout)
    (folder / "worker.err").write_bytes(result.stderr)
    (folder / "worker.json").write_text(json.dumps(dict(
        command=worker, exit=result.returncode, pack_ns=packed - begin, total_ns=end - begin)))
    sys.stderr.buffer.write(result.stderr)
    if not result.returncode:
        raise RuntimeError("worker produced an object, but the analysis path lacks an rlib writer")
    return result.returncode


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
