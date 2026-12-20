"""Check the development toolchain. This fixture is outside the benchmark suite."""

import os
from pathlib import Path
import subprocess
import tempfile
import time

compiler = os.environ.get("RUSTC", "rustc")
subprocess.run([compiler, "-Vv"], check=True)
with tempfile.TemporaryDirectory() as work:
    binary = Path(work) / "smoke"
    start = time.monotonic_ns()
    subprocess.run(
        [compiler, "--edition=2021", "-O", "tools/smoke.rs", "-o", binary], check=True
    )
    elapsed_ms = (time.monotonic_ns() - start) / 1e6
    for value, expected in [("0", "0"), ("5", "15"), ("100", "5050")]:
        result = subprocess.check_output([binary, value], text=True).strip()
        if result != expected:
            raise SystemExit(f"input {value}: expected {expected}, got {result}")
    print(f"Native smoke passed. Single compile + link: {elapsed_ms:.1f} ms")
