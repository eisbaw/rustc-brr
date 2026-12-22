"""Measure Cargo discovery overhead independently from resident compilation."""

from contextlib import ExitStack
from pathlib import Path
import json
import random
from statistics import median
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "executable-cargo"))
from workload import DRIVER, ex, prepare, require, programs
from build import build

MODES = ("stock", "cpu", "gpu", "cpu_shared", "gpu_shared")
COUNT = 5


def endpoint(root, tag, mode, traced=False):
    srv = ex.service(root / tag, mode.split("_")[0], 8, traced)
    if mode.startswith("gpu"):
        srv.settings["GPU_SOURCE_SCAN"] = "1"
    return srv


def invoke(root, mode, phase, srv):
    shared = mode.endswith("_shared")
    if shared:
        directory = srv.path / "discovery"
        directory.mkdir(mode=0o700, exist_ok=True)
        srv.env["GPU_DISCOVERY"] = str(directory)
    try:
        row = build(root, mode, phase, srv, cold=phase == "cold")
    finally:
        if shared:
            del srv.env["GPU_DISCOVERY"]
    if not srv:
        return row
    actions = root / "attempts" / row["tag"] / "actions"
    probes = sorted(
        [
            p
            for f in actions.glob("*.json")
            if (p := json.loads(f.read_text()))["kind"] == "probe"
        ],
        key=lambda p: p["begin_us"],
    )
    require([p["command"][1] for p in probes] == ["-vV", "-", "-vV"], probes)
    if shared:
        expected = (
            ["miss", "miss", "hit"]
            if phase in ("cold", "warmup", "profile")
            else ["hit"] * 3
        )
        require([p["discovery"] for p in probes] == expected, probes)
    else:
        require(not any("discovery" in p for p in probes), probes)
    return row


def controls(root, srv, phase):
    mode = "gpu_shared"
    actions = root / "attempts" / (phase + "-" + mode) / "actions"
    directory = srv.path / "discovery"
    tests = root / "probes"
    tests.mkdir()
    env = ex.check.env_for(tests)
    env.update(
        srv.env,
        GPU_DISCOVERY=str(directory),
        RUSTC=str(ex.control.RUSTC),
        RUSTC_WRAPPER=str(DRIVER),
        GPU_ACTIONS=str(tests),
        GPU_SSA_MASK=str(ex.MASK),
    )
    commands = {
        p["command"][1]: p["command"]
        for f in actions.glob("*.json")
        if (p := json.loads(f.read_text()))["kind"] == "probe"
    }
    for kind, name in [("-vV", "version"), ("-", "target")]:
        expected = subprocess.check_output(commands[kind], env=env, input=b"")
        descriptor = (directory / name).read_bytes()
        require(descriptor.split(b"\n\n", 1)[1] == expected, name)
        actual = subprocess.check_output([DRIVER, *commands[kind]], env=env, input=b"")
        require(actual == expected, name)
    results = {}

    def reject(name, cmd, **override):
        p = subprocess.run(
            [DRIVER, *cmd],
            env={**env, **override},
            input=b"",
            capture_output=True,
            timeout=10,
        )
        require(p.returncode and not p.stdout and b"error:" in p.stderr, (name, p))
        results[name] = p.stderr.decode()

    target = commands["-"]
    reject("worker_digest", target, GPU_WHOLE_DIGEST="0" * 64)
    reject("worker_file", target, GPU_WHOLE_SERVER=str(ex.FLAT))
    other = str(ex.check.RUSTC)
    reject("compiler", [other, *target[1:]], RUSTC=other)
    reject("source_flag", [*target, "--emit=link"])
    path = directory / "target"
    original = path.read_bytes()
    try:
        path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
        reject("changed", target)
        path.write_bytes(original[:18])
        reject("truncated", target)
    finally:
        path.write_bytes(original)
    ex.write(tests / "negative.json", results)


def stats(batch):
    ms = {m: r["total_ns"] / 1e6 for m, r in batch.items()}
    ratios = {m: x / ms["gpu_shared"] for m, x in ms.items() if m != "gpu_shared"}
    return dict(
        ms=ms,
        ratios=ratios,
        prefix_ms={m: r["prefix_us"] / 1000 for m, r in batch.items() if m != "stock"},
        span_ms={m: r["span_us"] / 1000 for m, r in batch.items() if m != "stock"},
    )


def run():
    root = prepare("target-discovery", modes=MODES, edit=None, persistent=COUNT)
    rng = random.Random(programs.SEED)
    groups = {"cold": {}}
    for mode in rng.sample(MODES, len(MODES)):
        with ExitStack() as stack:
            srv = (
                stack.enter_context(endpoint(root, "cold-service-" + mode, mode))
                if mode != "stock"
                else None
            )
            groups["cold"][mode] = invoke(root, mode, "cold", srv)
    with ExitStack() as stack:
        services = {
            m: stack.enter_context(endpoint(root, m, m)) for m in ("cpu", "gpu")
        }
        services["stock"] = None
        for phase in ["warmup", *map(str, range(COUNT))]:
            groups[phase] = {
                m: invoke(root, m, phase, services[m.split("_")[0]])
                for m in rng.sample(MODES, len(MODES))
            }
        controls(root, services["gpu"], "warmup")
    baseline = groups["cold"]["cpu"]["products"]
    with endpoint(root, "profile", "gpu", True) as traced:
        profile = invoke(root, "gpu_shared", "profile", traced)
    data = ex.trace(traced, profile["wall_ns"])
    ex.write(root / "trace.json", data)
    for row in [profile] + [row for group in groups.values() for row in group.values()]:
        for n, p in row["products"].items():
            require(p["outputs"] == baseline[n]["outputs"], n)
            if row["mode"] != "stock":
                require(p["digest"] == baseline[n]["digest"], n)
    samples = [stats(groups[str(i)]) for i in range(COUNT)]
    summary = dict(cold=stats(groups["cold"]), samples=samples)
    for key in samples[0]:
        summary[key] = {m: median(s[key][m] for s in samples) for m in samples[0][key]}
    ex.write(root / "summary.json", summary)
    print(summary["ms"], summary["ratios"], flush=True)


if __name__ == "__main__":
    run()
