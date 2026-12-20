"""Time offline Cargo builds against the GX10 stage 1 control."""

import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

import control
import corpus

SCENARIOS = ("release", "dev", "noop", "leaf", "public")
REPETITIONS = 10


def snapshot():
    return dict(load=os.getloadavg(), memory=Path("/proc/meminfo").read_text(),
                governors={p.parent.name: p.read_text().strip() for p in
                           Path("/sys/devices/system/cpu/cpufreq").glob("policy*/scaling_governor")},
                gpu=control.output("nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv"))


def prepare(directory, *, candidate=False, rustflags=""):
    directory.mkdir(parents=True)
    identity = control.preflight()
    if candidate:
        identity["candidate"] = control.verified_candidate(control.CANDIDATE_RUSTC, identity["fork"])
    os.environ["RUSTC"] = identity["candidate"]["rustc"] if candidate else identity["rustc"]
    identity["profile_rustc"] = os.environ["RUSTC"]
    cargo_home = check_cargo_config(directory)
    identity.update(started=datetime.datetime.now(datetime.UTC).isoformat(), system=snapshot(),
                    rustflags=rustflags, jobs=corpus.JOBS, cargo_home=str(cargo_home), argv=sys.argv)
    (directory / "metadata.json").write_text(json.dumps(identity, indent=2))
    for path in ("baseline.py", "corpus.py", "control.py"):
        shutil.copyfile(corpus.ROOT / "tools" / path, directory / path)
    return {k: v for k, v in identity.items() if k.endswith("_sha256")}


def check_cargo_config(directory):
    """Refuse unrecorded Cargo settings without copying potentially private configs."""
    cargo_home = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo"))
    for folder in [cargo_home, *(p / ".cargo" for p in [directory, *directory.parents])]:
        for config in ("config", "config.toml"):
            if (folder / config).exists():
                raise SystemExit(f"Unexpected Cargo configuration: {folder / config}")
    return cargo_home


def invoke(command, work, env, log):
    with log.with_suffix(".jsonl").open("xb") as out, log.with_suffix(".stderr").open("xb") as err:
        start = time.monotonic_ns()
        with subprocess.Popen(command, cwd=work, env=env, stdout=out, stderr=err) as proc:
            _, status, usage = os.wait4(proc.pid, 0)
            wall = time.monotonic_ns() - start
            proc.returncode = os.waitstatus_to_exitcode(status)
    result = dict(command=command, exit=proc.returncode, wall_ns=wall,
                  user_s=usage.ru_utime, system_s=usage.ru_stime, maxrss_kib=usage.ru_maxrss)
    log.with_suffix(".json").write_text(json.dumps(result))
    if proc.returncode:
        raise SystemExit(f"Cargo exited {proc.returncode}: {log.with_suffix('.stderr')}")
    return result


def trial(directory, name, args, expected, scenario, iteration):
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        work = shutil.copytree(corpus.SUITE, Path(tmp) / "workspace")
        target = Path(tmp) / "target"
        profile = "release" if scenario == "release" else "dev"
        env = corpus.build_env(target)
        command = corpus.build_command(name, profile)
        stem = f"{name}-{scenario}-{iteration}"
        if scenario in ("noop", "leaf", "public"):
            invoke(command, work, env, directory / (stem + "-prime"))
            corpus.check_output(target / "debug" / name, args, expected)
        if scenario in ("leaf", "public"):
            expected += corpus.edit(work, name, scenario)
            if iteration == 0:
                # Check the deterministic edited output against a clean copy before sampling.
                reference = Path(tmp) / "reference"
                invoke(command, work, corpus.build_env(reference), directory / (stem + "-reference"))
                corpus.check_output(reference / "debug" / name, args, expected)
        log = directory / stem
        result = invoke(command, work, env, log)
        messages = map(json.loads, log.with_suffix(".jsonl").read_text().splitlines())
        rebuilt = {m["target"]["name"] for m in messages
                   if m["reason"] == "compiler-artifact" and not m["fresh"]}
        required = {"noop": set(), "leaf": {name}, "public": {name, "bench_input"}}
        if (rebuilt != required[scenario] if scenario in required else name not in rebuilt):
            raise SystemExit(f"{stem}: unexpected rebuilt targets {rebuilt}")
        binary = target / ("release" if profile == "release" else "debug") / name
        corpus.check_output(binary, args, expected)
        return dict(result, rebuilt=sorted(rebuilt), binary_bytes=binary.stat().st_size)


def measure(directory):
    hashes = prepare(directory)
    # Catch missing compiler components across the suite before the first timed case.
    compatibility = directory / "compatibility"
    compatibility.mkdir()
    for name, (args, expected) in corpus.cases().items():
        trial(compatibility, name, args, expected, "release", 0)
    with (directory / "samples.jsonl").open("x", buffering=1) as samples:
        for name, (args, expected) in corpus.cases().items():
            for scenario in SCENARIOS:
                print(name, scenario, time.ctime(), flush=True)
                for iteration in range(REPETITIONS + 1):
                    row = dict(hashes, package=name, scenario=scenario, iteration=iteration,
                               warmup=iteration == 0, load=os.getloadavg())
                    try:
                        row.update(trial(directory, name, args, expected, scenario, iteration))
                    except (Exception, SystemExit):
                        row["failure"] = traceback.format_exc()
                        raise
                    finally:
                        print(json.dumps(row), file=samples)
    (directory / "finished.json").write_text(json.dumps(snapshot()))


if __name__ == "__main__":
    measure(Path(sys.argv[1]).resolve())
