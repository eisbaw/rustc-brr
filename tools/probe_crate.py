#!/usr/bin/env python3
"""Probe each frozen Cargo unit separately, then build the CPU reference normally."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


args = sys.argv[1:]
if "--out-dir" in args and "--crate-name" in args:
    directory = Path(tempfile.mkdtemp(dir=os.environ["COVERAGE_RECORDS"]))
    probe = args.copy()
    probe[probe.index("--out-dir") + 1] = str(directory)
    env = dict(os.environ, RUSTC_GPU_BACKEND=os.environ["COVERAGE_WORKER"])
    result = subprocess.run(probe, env=env, capture_output=True)
    (directory / "stderr").write_bytes(result.stderr)
    # Cargo uses JSON diagnostics. Require our driver error rather than a failure
    # from Cargo, a missing dependency or an unrelated front-end diagnostic.
    errors = [event["message"] for event in map(json.loads, result.stderr.splitlines())
              if event.get("level") == "error" and "GPU unsupported" in event["message"]]
    if result.returncode != 1 or len(errors) != 1 or "requires absolute worker" not in errors[0]:
        sys.stderr.buffer.write(result.stderr)
        sys.exit(f"Changed GPU coverage for {probe}. Re-evaluate the unit before reporting.")
    record = dict(package=os.environ["CARGO_PKG_NAME"], version=os.environ["CARGO_PKG_VERSION"],
                  crate=args[args.index("--crate-name") + 1], kind=args[args.index("--crate-type") + 1],
                  gpu=errors[0], native="CPU")
    (directory / "unit.json").write_text(json.dumps(record))
os.execv(args[0], args)
