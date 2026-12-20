"""Resample paired observations within each frozen package from confirmation.py."""

from collections import defaultdict
from itertools import combinations
import json
from pathlib import Path
import random
from statistics import geometric_mean, median
import sys

import baseline
import confirmation as run
import control
import corpus

N = 10000


def interval(samples):
    ordered = sorted(samples)
    return [ordered[N//40-1], ordered[-N//40]]


def paired(values, rng):
    return dict(pairs=values, median=median(values),
                ci95=interval(median(rng.choices(values, k=len(values))) for _ in range(N)))


def suite(rows, rng):
    pairs = [r["speedup"]["pairs"] for r in rows.values()]
    boot = (geometric_mean(median(rng.choices(v, k=len(v))) for v in pairs) for _ in range(N))
    return dict(speedup=geometric_mean(map(median, pairs)), ci95=interval(boot))


def fold(groups, contender, rng):
    orders = [list(g) for g in groups]
    if len(groups) != 11 or any(set(g) != set(groups[0]) for g in groups):
        raise ValueError("Incomplete paired groups")
    for a,b in combinations(groups[0], 2):
        if sum(o.index(a) < o.index(b) for o in orders[1:]) != 5:
            raise ValueError("Unbalanced paired groups")
    rows = groups[1:]
    def ratio(a, b, field="wall_ns"):
        return paired([r[a][field]/r[b][field] for r in rows], rng)
    result = dict(speedup=ratio("stock", contender), modes={})
    release = "runtime_ns" in rows[0][contender]
    for mode in rows[0]:
        samples = [r[mode] for r in rows]
        metrics = result["modes"][mode] = dict(
            wall_ms=median(r["wall_ns"] for r in samples)/1e6,
            peak_kib=max(r["maxrss_kib"] for r in samples),
            binary_bytes=median(r["binary_bytes"] for r in samples))
        if release:
            metrics.update(runtime_us=median(r["runtime_ns"] for r in samples)/1e3,
                           text_bytes=median(r["text_bytes"] for r in samples))
        if mode not in ("stock", contender):
            metrics["relative_to_candidate"] = ratio(mode, contender)
    if release:
        result.update(runtime_ratio=ratio(contender, "stock", "runtime_ns"),
                      units=rows[0][contender]["units"], gpu_calls=rows[0][contender]["gpu_calls"])
        if "stream" in rows[0][contender]:
            cold = [r[contender] for r in rows]
            result["cold_service"] = dict(
                init_ms=median(r["stream"]["init_us"]/1000 for r in cold),
                launch_to_listen_ms=median(r["stream"]["start_ns"]/1e6 for r in cold),
                cargo_ms=median(r["cargo_ns"]/1e6 for r in cold),
                post_cargo_overhead_ms=median(
                    (r["wall_ns"] - r["cargo_ns"] - r["stream"]["start_ns"])/1e6 for r in cold),
                host_peak_kib=max(r["stream"]["maxrss_kib"] for r in cold),
                device_bytes=max(r["stream"]["device_bytes"] for r in cold),
                pinned_bytes=max(r["stream"]["pinned_bytes"] for r in cold))
    return result


def read(root, phase):
    identity = json.loads((root / "manifest.json").read_text())
    if (identity["phase"] != phase or identity["revision"] != control.PIN or
        identity["fork"]["revision"] != run.FORK or identity["corpus_sha256"] != corpus.digest()
        or not (root / "finished.json").exists()):
        raise ValueError(f"{root}: incomplete or wrong phase, corpus or compiler")
    return identity


def verify_environment(identities):
    for key in ("rustc", "version", "rustc_sha256", "source_sha256", "sysroot_sha256",
                "candidate", "bootstrap", "worker_sources_sha256", "server", "client", "flat",
                "fresh", "tools_sha256", "candidates_sha256", "cargo", "host", "linker",
                "gpu", "cuda", "cpus", "seed"):
        if any(m[key] != identities[0][key] for m in identities[1:]):
            raise ValueError(f"Inconsistent {key} across phases")


def verify_settings(identity, row):
    """Validate recorded GX10 roles without requiring a GX10 filesystem locally."""
    mode = row["mode"]
    expected = run.settings(row["name"], mode)
    rustc = Path(identity["candidate"]["rustc"])
    expected["RUSTC"] = identity["rustc"] if mode == "stock" else str(rustc)
    if mode in ("flat", "cold", "warm") and row["name"] == run.SELECTED:
        backend = "flat-worker" if mode == "flat" else "batch-client"
        expected["RUSTC_GPU_BACKEND"] = str(rustc.parents[6] / backend)
    if row["settings"] != expected:
        raise ValueError(f"Wrong recorded compiler or switches for {mode}")
    if "stream" in row:
        verify_stream(identity, row["stream"], 1)


def verify_stream(identity, stream, count):
    if (stream["version"] != identity["worker_sources_sha256"] or
            not run.DEVICE.items() <= stream.items()):
        raise ValueError("Wrong service version or schedule")
    calls = stream["calls"]
    run.check_calls(calls, count)
    if (any(r[3:9] != sorted(r[3:9]) for r in calls) or
            any(b[3] < a[8] for a,b in zip(calls, calls[1:]))):
        raise ValueError("Invalid one-slot dispatch ordering")


def samples(root, phase, identity):
    expected = {(name, scenario) for name in corpus.cases()
                for scenario in (baseline.SCENARIOS[1:] if phase=="developer" else ("release",))
                if phase == "release" or (phase == "warm") == (name == run.SELECTED)}
    groups = defaultdict(lambda: defaultdict(dict))
    for row in map(json.loads, (root / "samples.jsonl").read_text().splitlines()):
        key = row["name"], row["scenario"]
        group = groups[key][row["iteration"]]
        mode = row["mode"]
        if "failure" in row or row["exit"] or mode in group:
            raise ValueError(f"Failed or duplicate sample {key}")
        verify_settings(identity, row)
        if phase != "developer":
            selected = key[0] == run.SELECTED
            dispatch = int(selected and mode in ("cold","warm"))
            if selected and (dispatch or mode == "flat"):
                if not (row.get("member") or {}).get("sha256"):
                    raise ValueError(f"Missing mixed object in {key}")
            if row["gpu_calls"] != dispatch:
                raise ValueError(f"Unexpected dispatch {key}")
            if phase == "release":
                run.check_calls(row.get("stream", {}).get("calls", []), dispatch)
        group[mode] = row
    if set(groups) != expected:
        raise ValueError(f"Missing package or scenario in {root}")
    if phase == "warm":
        stream = json.loads((root / "service.json").read_text())
        verify_stream(identity, stream, 11)
        builds = groups[run.SELECTED, "release"].values()
        for trial, event in zip(builds, stream["calls"], strict=True):
            row = trial["warm"]
            if not row["start_ns"]//1000 <= event[3] <= event[8] <= row["end_ns"]//1000:
                raise ValueError(f"Dispatch {event[0]} outside its Cargo trial")
    rng = random.Random(run.batch.SEED)
    for (name, scenario), runs in groups.items():
        modes = {"stock", "cold"}
        if phase == "warm":
            modes = {"stock", "warm"}
        if phase == "release":
            modes.add("fork")
            if name == run.SELECTED:
                modes |= {"flat","frontend","matched"}
        if list(runs) != list(range(11)) or set(runs[0]) != modes:
            raise ValueError(f"Unexpected trials {name} {scenario}")
        yield name, scenario, fold(list(runs.values()), "warm" if phase == "warm" else "cold", rng)


def report(release, warm, profile, developer):
    paths = dict(release=release, warm=warm, profile=profile, developer=developer)
    identities = [read(root, phase) for phase, root in paths.items()]
    verify_environment(identities)
    identity = identities[0]
    profiles = json.loads((profile / "profiles.json").read_text())
    verify_stream(identity, profiles["service"], 1)
    if set(profiles["packages"]) != set(corpus.cases()):
        raise ValueError("Missing or unexpected profile")
    members = {(json.loads(line).get("member") or {}).get("sha256")
               for phase in (release, warm) for line in (phase / "samples.jsonl").read_text().splitlines()}
    if len(members - {None}) != 1:
        raise ValueError("Reference object changed between trials")
    cold = {name:row for name,_,row in samples(release, "release", identity)}
    persistent = cold | {name:row for name,_,row in samples(warm, "warm", identity)}
    service = json.loads((warm / "service.json").read_text())
    persistent[run.SELECTED]["warm_service"] = service
    dev = defaultdict(dict)
    for name, scenario, row in samples(developer, "developer", identity):
        dev[name][scenario] = row
    rng = random.Random(run.batch.SEED)
    return dict(paths={k:str(p) for k,p in paths.items()}, cold=cold, warm=persistent,
                cold_suite=suite(cold, rng), warm_suite=suite(persistent, rng),
                profiles=profiles,
                developer=dev, unsupported_dev=[run.SELECTED])


if __name__ == "__main__":
    print(json.dumps(report(*map(Path,sys.argv[1:])), indent=2))
