"""Separate GX10 release diagnostics. Never include these runs in latency samples."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

import baseline
import control
import corpus


def trace(directory, *, candidate=False, modes=("default", "llvm"), rustflags=""):
    baseline.prepare(directory, candidate=candidate, rustflags=rustflags)
    shutil.copyfile(__file__, directory / "trace.py")
    measureme = corpus.ROOT / "runs/measureme"
    revision = control.output("git", "rev-parse", "HEAD", cwd=measureme)
    if revision != "d3d4cac8b18d53b55e6d5425371a4422c9d83c86" or control.output("git", "status", "--porcelain", cwd=measureme):
        raise SystemExit("Expected the pinned, clean measureme checkout under runs/measureme")
    (directory / "measureme.txt").write_text(revision)
    for name, (args, expected) in corpus.cases().items():
        for mode in modes:
            output = directory / name / mode
            output.mkdir(parents=True)
            print(output, flush=True)
            with tempfile.TemporaryDirectory(dir=output) as temp:
                work = shutil.copytree(corpus.SUITE, Path(temp) / "workspace")
                target = Path(temp) / "target"
                env = corpus.build_env(target)
                events = "default,llvm" if mode == "llvm" else "default"
                env["RUSTFLAGS"] = f"{rustflags} -Zself-profile={output} -Zself-profile-events={events}".strip()
                command = corpus.build_command(name, "release") + ["--timings", "--verbose"]
                started = time.time_ns()
                baseline.invoke(command, work, env, output / "cargo")
                corpus.check_output(target / "release" / name, args, expected)
                (output / "flags.json").write_text(json.dumps(dict(start_ns=started, flags=env["RUSTFLAGS"], rustc=env["RUSTC"])))
                shutil.copyfile(target / "cargo-timings/cargo-timing.html", output / "timing.html")
            profiles = sorted(output.glob("*.mm_profdata"))
            if not profiles:
                raise SystemExit(f"No profiles in {output}")
            for path in profiles:
                subprocess.run([measureme / "target/release/summarize", "summarize", "--json", path],
                               cwd=output, check=True)
            if mode == "default":
                subprocess.run([measureme / "target/release/crox", "--dir", output,
                                "--minimum-duration", "1"], cwd=output, check=True)
    (directory / "finished.json").write_text(json.dumps(baseline.snapshot()))


if __name__ == "__main__":
    trace(Path(sys.argv[1]).resolve())
