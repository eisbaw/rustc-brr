"""Paired generated Cargo screens on fixed 8, 32 and 64 executable graphs."""

import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import random
import resource
from statistics import median
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / n) for n in ("executable-cargo", "lexer-library")]
from workload import DRIVER, REGISTERED, ex, graph, prepare, programs, require, sha, source
from build import build, verify_actions
from artifact_clock import timed_cargo
from resident import fields

SLOTS = dict(cpu4=4, cpu8=8, serial=4, packed=4)
GPU = ("serial", "packed")
SETTINGS = dict(GPU_SOURCE_SCAN="1", GPU_COLD_ARENA="device", GPU_COLD_PACK="1")
MODES = ["stock", *SLOTS]
TRIALS = 3


def read(path):
    return json.loads(path.read_text())


def service(root, tag, mode, trace=False):
    if mode == "stock":
        return nullcontext()
    srv = ex.Service(
        root / tag, executable=ex.check.WORKER if mode in GPU else ex.FLAT,
        slots=SLOTS[mode], large=True, trace=trace, warm=trace,
        mode="serial" if mode == "serial" else "live",
    )
    if mode in GPU:
        srv.settings.update(SETTINGS)
    discovery = srv.path / "discovery"
    discovery.mkdir(mode=0o700)
    srv.env["GPU_DISCOVERY"] = str(discovery)
    return srv


def freeze(root, size):
    design = read(root / "design.json")
    inputs = design["inputs"]
    require(inputs.keys() == graph(size).keys() and programs.SEED == 520023, size)
    require(len({r["digest"] for r in inputs.values()}) == size, "duplicate sources")
    for name, i in graph(size).items():
        require(inputs[name]["seed"] == programs.SEED + i, name)
    rng = random.Random(programs.SEED + size)
    design.update(
        generated=True, model_count=size, settings=SETTINGS, slots=SLOTS,
        cold=TRIALS, exclude_first=True, primary="packed", jobs=8,
        orders=[rng.sample(MODES, len(MODES)) for _ in range(TRIALS + 1)],
    )
    ex.write(root / "design.json", design)
    return design


def verify_inputs(root, design):
    files = root / "project/src/bin"
    require({p.stem for p in files.glob("*.rs")} == design["inputs"].keys(), files)
    for name, row in design["inputs"].items():
        require(sha(source(root, name).read_bytes()) == row["digest"], name)
    info = read(root / "inputs.json")
    for f in (DRIVER, ex.FLAT, ex.check.WORKER):
        require(sha(f.read_bytes()) == info["binaries"][f.name], f)


def actions(root, row):
    folder = root / "attempts" / row["tag"] / "actions"
    return [read(path) for path in folder.glob("*.json")]


def invoke(root, size, phase, mode, srv, reference, *, cold=False):
    # RUSAGE_CHILDREN includes Cargo, rustc and wrappers. The worker is still
    # alive here. Its lifetime CPU time is recorded separately with its pair.
    host = {}

    def clock(*args):
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        p, end = timed_cargo(*args)
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        host.update(
            user_ms=(after.ru_utime - before.ru_utime) * 1000,
            system_ms=(after.ru_stime - before.ru_stime) * 1000,
        )
        return p, end

    row = build(
        root, mode, phase, srv, charge_launch=bool(cold and srv),
        model_count=size, timed_cargo=clock,
    )
    row["host"] = host
    require(row["artifacts_ns"].keys() == graph(size).keys() and not row["fresh"], phase)
    deps = root / "targets" / row["tag"] / "release/deps"
    require(not any(deps.glob("*.rmeta")) and not any(deps.glob("*.rlib")), deps)
    for name, p in row["products"].items():
        require(reference.setdefault(name, p["outputs"]) == p["outputs"], (name, mode))
        if srv:
            require(reference.setdefault(("elf", name), p["digest"]) == p["digest"], name)
            require(f"# env-dep:GPU_MODEL_COUNT={size}" in p["dep_info"].splitlines(), name)
    if srv:
        probes = sorted(
            (a for a in actions(root, row) if a["kind"] == "probe"),
            key=lambda a: a["begin_us"],
        )
        require([p["command"][1] for p in probes] == ["-vV", "-", "-vV"], probes)
        first = cold or phase == "trace"
        require([p["discovery"] for p in probes] ==
                (["miss", "miss", "hit"] if first else ["hit"] * 3), probes)
    return row


def queue_depth(requests):
    """Count requests waiting for acceptance or the serial lock, excluding upload."""
    events = []
    for r in requests:
        require(r["sent"] <= r["accepted"] <= r["received"] <= r["begin"], r)
        for start, end in [(r["sent"], r["accepted"]), (r["received"], r["begin"])]:
            if start < end:
                events.extend(((start, 1), (end, -1)))
    peak = waiting = 0
    for _, delta in sorted(events):
        waiting += delta
        peak = max(peak, waiting)
    return peak


def measures(row):
    products = row["products"]
    start = row.get("launch_ns", row["begin_ns"])
    times = list(row["artifacts_ns"].values())
    total = row["total_ns"]
    require(row["end_ns"] - start == total and min(times) >= start, row["tag"])
    result = dict(
        tag=row["tag"], total_ms=total / 1e6, cargo_ms=row["wall_ns"] / 1e6,
        first_ms=(min(times) - start) / 1e6, last_ms=(max(times) - start) / 1e6,
        exit_tail_ms=max(0, row["end_ns"] - max(times)) / 1e6,
        reader_lag_ms=max(0, max(times) - row["end_ns"]) / 1e6,
        bodies_per_second=1024 * len(products) * 1e9 / total,
        runtime_ms=median(t for p in products.values() for t in p["runtime_ns"]) / 1e6,
        bytes=sum(p["size"] for p in products.values()), host=row["host"],
        memory_kib=row["memory_kib"],
    )
    if "requests" in row:
        req = row["requests"]
        result.update(
            first_sent_ms=(min(r["sent"] for r in req) * 1000 - start) / 1e6,
            queue_ms=median(r["queue_us"] for r in req) / 1000,
            peak_waiting=queue_depth(req),
            max_queue_ms=max(r["queue_us"] for r in req) / 1000,
            service_ms=median(r["complete"] - r["begin"] for r in req) / 1000,
            slots_used=len({r["slot"] for r in req}),
            max_scratch_bytes=max(r["used"] for r in req),
            request_span_ms=row["span_us"] / 1000,
            post_service_ms=row["tail_us"] / 1000,
        )
    return result


def lifecycle(srv, mode, first):
    stats = dict(srv.stats)
    require(
        srv.start <= stats["begin_us"] * 1000 <= stats["ready_us"] * 1000
        <= min(r["accepted"] for r in first["requests"]) * 1000
        and int(stats["slots"]) == SLOTS[mode]
        and stats["mode"] == ("serial" if mode == "serial" else "live"),
        stats,
    )
    stats["ready_ms"] = (stats["ready_us"] * 1000 - srv.start) / 1e6
    if mode in GPU:
        lines = srv.log.read_text().splitlines()
        (arena,) = [fields(l) for l in lines if l.startswith("arena ")]
        (drained,) = [fields(l) for l in lines if l.startswith("drained ")]
        require(arena.pop("policy") == "device" and int(stats["device"]) == 4 * (192 << 20), stats)
        stats.update({k: int(v) for k, v in (arena | drained).items()})
    return stats


def controls(root, size, srv, row):
    """Reject an out-of-range name before submission and cross real response nonces."""
    logs = actions(root, row)
    selected = [a for a in logs if a["kind"] == "selected"]
    cmd = selected[0]["command"]
    bad = f"model{size}"
    env = ex.check.env_for(root)
    env.update(RUSTC=cmd[0], RUSTC_WRAPPER=str(DRIVER), GPU_MODEL_COUNT=str(size),
               CARGO_BIN_NAME=bad, CARGO_CRATE_NAME=bad, CARGO_PKG_NAME="models",
               CARGO_PRIMARY_PACKAGE="1")
    p = subprocess.run([DRIVER, *cmd], env=env, cwd=root / "project",
                       capture_output=True, timeout=5)
    require(p.returncode == 1 and b"unexpected Cargo target" in p.stderr, p.stderr)
    slots = {r["nonce"]: r["slot"] for r in row["requests"]}
    a = selected[0]
    b = next(item for item in selected if slots[item["nonce"]] != slots[a["nonce"]])
    crossed_slots = [slots[item["nonce"]] for item in (a, b)]
    a["nonce"], b["nonce"] = b["nonce"], a["nonce"]
    try:
        verify_actions(logs, row["requests"], graph(size), root,
                       root / "targets" / row["tag"], row["products"], False, srv, DRIVER)
    except RuntimeError as err:
        require(err.args == (a,), err)
    else:
        raise RuntimeError("crossed response accepted")
    return dict(rejected_target=bad, crossed=[a["crate"], b["crate"]], slots=crossed_slots)


def profile(root, size, mode, reference):
    with service(root, "profile-" + mode, mode, trace=True) as srv:
        row = invoke(root, size, "trace", mode, srv, reference)
    trace = ex.trace(srv, row["wall_ns"])
    events = sorted(
        marker for _, start, end, *_ in trace["kernels"]
        for marker in [(start, 1), (end, -1)]
    )
    active = peak = 0
    for _, delta in events:
        active += delta
        peak = max(active, peak)
    ex.write(root / ("trace-" + mode + ".json"), trace)
    result = dict(
        peak=peak, overlap_us=trace["overlap_us"], union_us=trace["kernel_union_ns"] / 1000,
        overlap_fraction=trace["overlap_us"] * 1000 / trace["kernel_union_ns"],
        cargo_fraction=trace["fraction"], totals_ns=trace["totals_ns"],
    )
    if mode == "packed":
        result["guards"] = controls(root, size, srv, row)
    print("trace", size, mode, peak, result["overlap_us"], flush=True)
    return result


def summarize(samples):
    for group in samples:
        gpu = group["packed"]
        for mode, row in group.items():
            row.update(
                speedup_vs_stock=group["stock"]["total_ms"] / row["total_ms"],
                speedup_of_packed=row["total_ms"] / gpu["total_ms"],
                runtime_vs_stock=row["runtime_ms"] / group["stock"]["runtime_ms"],
                gap_10x_ms=row["total_ms"] - group["stock"]["total_ms"] / 10,
            )
    medians = {}
    for mode in MODES:
        medians[mode] = {
            k: median(group[mode][k] for group in samples)
            for k, value in samples[0][mode].items() if isinstance(value, (int, float))
        }
    return dict(samples=samples, medians=medians)


def run(size):
    root = prepare(f"source-throughput-{size}", modes=MODES, edit=None, model_count=size)
    design = freeze(root, size)
    reference = {}
    trials = []
    for i, order in enumerate(design["orders"]):
        group = dict(cold={}, persistent={}, services={})
        for mode in order:
            verify_inputs(root, design)
            with service(root, f"pair{i}-{mode}", mode) as srv:
                first = invoke(root, size, f"cold{i}", mode, srv, reference, cold=True)
                repeat = invoke(root, size, f"warm{i}", mode, srv, reference)
            if srv:
                group["services"][mode] = lifecycle(srv, mode, first)
            group["cold"][mode] = measures(first)
            group["persistent"][mode] = measures(repeat)
        trials.append(group)
        ex.write(root / "progress.json", trials)
    summary = dict(size=size, generated=True, warmup=trials[0],
                   services=[g["services"] for g in trials[1:]])
    for kind in ("cold", "persistent"):
        data = summary[kind] = summarize([g[kind] for g in trials[1:]])
        print(kind, size, {m: round(v["total_ms"], 3) for m, v in data["medians"].items()})
    summary["traces"] = {m: profile(root, size, m, reference) for m in GPU}
    verify_inputs(root, design)
    ex.write(root / "summary.json", summary)
    return root, summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", type=int, nargs="+", choices=REGISTERED, default=REGISTERED)
    sizes = parser.parse_args().sizes
    if len(set(sizes)) != len(sizes):
        parser.error("duplicate graph size")
    results = {n: run(n) for n in sizes}
    for mode in ("stock", "cpu4", "cpu8", "serial"):
        faster = [n for n, (_, result) in results.items()
                  if result["cold"]["medians"][mode]["speedup_of_packed"] > 1]
        print("first tested cold win against", mode, min(faster, default=None))
