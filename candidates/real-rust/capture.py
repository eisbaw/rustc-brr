#!/usr/bin/env python3
"""The parent owns a fresh run directory. Exactly one worker per named crate."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

crate = os.environ["CARGO_CRATE_NAME"]
record = Path(os.environ["CAPTURE_DIR"]) / crate
record.mkdir()  # A duplicate submission is a test failure.
request = sys.stdin.buffer.read()
(record / "request").write_bytes(request)
start = time.monotonic_ns()
response = subprocess.run([os.environ["CAPTURE_WORKER"]], input=request,
                          capture_output=True, timeout=60)
end = time.monotonic_ns()
(record / "time.json").write_text(json.dumps(dict(crate=crate, start_ns=start, end_ns=end)))
(record / "stderr").write_bytes(response.stderr)
sys.stderr.buffer.write(response.stderr)
response.check_returncode()
(record / "worker.o").write_bytes(response.stdout)
sys.stdout.buffer.write(response.stdout)
