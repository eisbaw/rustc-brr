"""Fresh GX10 screens. Never mix diagnostic -Z builds into latency samples."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "source-confirmation"))
import suite
import profiles
from profiles import baseline, control, corpus, graph, require, save, cargo_epoch_ns

RUNS = control.ROOT / "runs"
TOOLS = RUNS / "measureme"
CASES = {"generic": "itertools", "derive-json": "serde_core"}
TAG = r"""#!/bin/sh
set -eu
if [ "$2" = "--crate-name" ] && [ -n "${CARGO_PKG_NAME:-}" ]; then
    printf '%s\n' "$1" "$CARGO_PKG_NAME" "$CARGO_PKG_VERSION" "$3" > "$TAG_DIR/$$"
    if [ "$3" = "$DETAIL" ]; then
        set -- "$@" "-Zself-profile=$TAG_DIR/.." "-Zself-profile-events=generic-activity,query-provider,query-keys,query-cache-hit,query-blocked"
    fi
fi
exec "$@"
"""


def build(root, package, mode, role):
    folder = root / f"{package}-{mode}-{role}"
    work, target = graph.workspace(folder)
    env = graph.env(target, mode)
    cmd = corpus.build_command(package, "release")
    if role != "bare":
        (folder / "pids").mkdir()
        wrapper = folder / "tag"
        wrapper.write_text(TAG)
        wrapper.chmod(0o700)
        env.update(RUSTC_WRAPPER=str(wrapper), TAG_DIR=str(folder / "pids"), DETAIL="")
        if role == "stages":
            env["RUSTFLAGS"] = f"-Zself-profile={folder} -Zself-profile-events=default"
            cmd.extend(["--timings", "--verbose"])
        else:
            env["DETAIL"] = CASES[package]
    mono = time.monotonic_ns()
    started = time.time_ns()
    row = baseline.invoke(cmd, work, env, folder / "cargo")
    drift = time.time_ns() - started - (time.monotonic_ns() - mono)
    require(abs(drift) < 1_000_000, "unstable UTC clock")
    corpus.check_output(target / "release" / package, *corpus.cases()[package])
    require("GPU receipt" not in (folder / "cargo.stderr").read_text(), "unexpected dispatch")
    print(folder.name, round(row["wall_ns"] / 1e6, 2), "ms", flush=True)
    save(folder / "trial.json", dict(row, compiler=env["RUSTC"], start_ns=started, drift_ns=drift))
    if role == "stages":
        html = (target / "cargo-timings/cargo-timing.html").read_text()
        epoch = cargo_epoch_ns(html, started, row["wall_ns"])
        units, _ = json.JSONDecoder().raw_decode(html.split("const UNIT_DATA = ", 1)[1])
        save(folder / "units.json", dict(epoch_ns=epoch, units=units))


def timeline(folder):
    trial = json.loads((folder / "trial.json").read_text())
    inputs = json.loads((folder / "units.json").read_text())
    units, epoch = inputs["units"], inputs["epoch_ns"]
    subprocess.run([TOOLS / "target/release/crox", "--dir", folder, "--minimum-duration", "1"],
                   cwd=folder, check=True)
    data = json.loads((folder / "chrome_profiler.json").read_text())
    profiles.bind(folder, units, data, trial["compiler"])
    result = profiles.reduce(units, data, epoch // 1000, trial["wall_ns"] // 1000,
                             (epoch - trial["start_ns"]) // 1000)
    result["cargo_start_ns"] = epoch
    save(folder / "timeline.json", result)


def collect():
    os.sched_setaffinity(0, suite.flat.CPUS)
    root = Path(tempfile.mkdtemp(prefix="query-schedule-", dir=RUNS))
    print(root, flush=True)
    revision = control.output("git", "rev-parse", "HEAD", cwd=TOOLS)
    require(revision == "d3d4cac8b18d53b55e6d5425371a4422c9d83c86"
            and not control.output("git", "status", "--porcelain", cwd=TOOLS), "measureme")
    save(root / "identity.json", dict(compilers=suite.identity(), measureme=revision,
                                    cpus=sorted(suite.flat.CPUS), cases=corpus.cases(),
                                    snapshot=baseline.snapshot()))
    baseline.check_cargo_config(root)
    for package in CASES:
        for role in ("bare", "stages", "queries"):
            for mode in ("stock", "disabled"):
                build(root, package, mode, role)
    for folder in sorted(root.glob("*-stages")):
        timeline(folder)
    return root



def decode(root):
    deps = TOOLS / "target/release/deps"
    # Both measureme 10 and the checkout are linked by crox. Use the latter's v9 records.
    raw, = [f for f in deps.glob("libmeasureme-*.rlib") if " measureme/src/lib.rs" in
            (deps / (f.stem[3:] + ".d")).read_text()]
    decoder = root / "decode"
    cmd = ["rustc", "--edition=2021", "-O", HERE / "decode.rs", "-L", f"dependency={deps}",
           "--extern", f"measureme={raw}", "-o", decoder]
    for name in ("analyzeme", "serde_json"):
        library, = deps.glob(f"lib{name}-*.rlib")
        cmd.extend(["--extern", f"{name}={library}"])
    subprocess.run(cmd, check=True)
    for folder in sorted(root.glob("*-queries")):
        trace, = folder.glob("*.mm_profdata")
        require((folder / "pids" / trace.stem.split("-")[-1]).read_text().splitlines()[-1]
                == trace.stem.split("-")[0], "wrong trace PID")
        print(folder.name, flush=True)
        subprocess.run([decoder, trace], cwd=folder, check=True)


def stages(root):
    import replay
    results = {}
    for package, selected in CASES.items():
        for mode in ("stock", "disabled"):
            key = f"{package}-{mode}"
            row = replay.replay(root / f"{key}-stages", selected)
            row["build_ns"] = {role: json.loads((root / f"{key}-{role}/trial.json").read_text())["wall_ns"]
                               for role in ("bare", "stages", "queries")}
            results[key] = row
            print(key, row["wall_us"], row["estimates"], row["partition_us"]["unclassified"], flush=True)
    save(root / "estimates.json", results)


def roots(root):
    import roots as body
    for folder in sorted(root.glob("*-queries")):
        results = body.analyze(folder)
        save(folder / "batches.json", results)
        print(folder.name, {**results, "batches": [b["count"] for b in results["batches"]]}, flush=True)


if __name__ == "__main__":
    root = collect()
    stages(root)
    decode(root)
    roots(root)
