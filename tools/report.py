"""Reconcile GX10 measurements with separate Cargo and rustc diagnostics."""

from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import statistics
import sys

import baseline
import corpus


def latency(directory):
    metadata = json.loads((directory / "metadata.json").read_text())
    hashes = {k: v for k, v in metadata.items() if k.endswith("_sha256")}
    if not (directory / "finished.json").exists() or metadata["corpus_sha256"] != corpus.digest():
        raise ValueError(f"{directory}: incomplete or wrong corpus")
    groups = defaultdict(list)
    with (directory / "samples.jsonl").open() as samples:
        for row in map(json.loads, samples):
            key = row["package"], row["scenario"]
            if ("failure" in row or row["exit"] or not hashes.items() <= row.items()
                    or row["iteration"] != len(groups[key]) or row["warmup"] != (row["iteration"] == 0)):
                raise ValueError(f"{key}: inconsistent or failed trial")
            groups[key].append(row)
    if set(groups) != {(n, s) for n in corpus.cases() for s in baseline.SCENARIOS}:
        raise ValueError("Missing or unexpected case")
    results = []
    with (directory / "compact.csv").open("w") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow("package scenario iteration wall_ns user_s system_s maxrss_kib".split())
        for key, rows in groups.items():
            if len(rows) != baseline.REPETITIONS + 1:
                raise ValueError(f"{key}: incomplete case")
            measured = rows[1:]
            for r in measured:
                writer.writerow([*key, r["iteration"], r["wall_ns"], r["user_s"], r["system_s"], r["maxrss_kib"]])
            times = [r["wall_ns"] / 1e6 for r in measured]
            results.append(dict(package=key[0], scenario=key[1], n=len(times),
                                median_ms=statistics.median(times), min_ms=min(times), max_ms=max(times),
                                cpu_ms=statistics.median((r["user_s"] + r["system_s"]) * 1000 for r in measured),
                                peak_kib=max(r["maxrss_kib"] for r in measured)))
    return results


# Earlier labels win overlapping slices in the descriptive wall-time breakdown.
LABELS = {
    "build_script": set(),
    "link": {"link_binary", "link_rlib", "run_linker"},
    "object": {"LLVM_module_codegen", "LLVM_module_codegen_emit_obj"},
    "llvm": {"LLVM_module_optimize", "LLVM_lto_optimize", "codegen_module_perform_lto"},
    "mir_opt": {"optimized_mir"},
    "mono": {"collect_and_partition_mono_items", "monomorphization_collector"},
    "lower": {"codegen_module", "compile_first_CGU_batch"},
    "mir_built": {"mir_built"},
    "borrow": {"mir_borrowck"},
    "mir_prepare": {"mir_drops_elaborated_and_const_checked"},
    "mir_check": {"MIR_checking"},
    "frontend": {"required_analysis", "type_check_crate", "parse_crate", "macro_expand_crate",
                 "resolver_for_lowering_raw", "expand_crate"},
}
LOOKUP = {name: category for category, names in LABELS.items() for name in names}
ELIGIBLE = {"object", "llvm", "mono", "mir_opt", "lower"}


def timeline(events, scripts, wall):
    """Partition elapsed microseconds once, even with nested queries and parallel CGUs."""
    changes = defaultdict(list)
    spans = {}
    for pid, start, end, label in events:
        lo, hi = spans.get(pid, (start, end))
        spans[pid] = min(lo, start), max(hi, end)
        if label in LOOKUP:
            category = LOOKUP[label]
            changes[start].append((pid, category, 1))
            changes[end].append((pid, category, -1))
    for pid, (start, end) in spans.items():
        changes[start].append((pid, "active", 1))
        changes[end].append((pid, "active", -1))
    for start, end in scripts:
        changes[start].append((-1, "build_script", 1))
        changes[end].append((-1, "build_script", -1))
    if not spans:
        raise ValueError("No compiler events")
    active = defaultdict(Counter)
    totals = Counter()
    exclusive = overlap = 0
    previous = 0
    for timestamp in sorted(changes):
        now = min(wall, max(0, timestamp))
        delta = now - previous
        if delta:
            owners = [{k for k, v in counter.items() if v}
                      for counter in active.values() if counter.total()]
            labels = set().union(*owners)
            winner = next((name for name in LABELS if name in labels), "unclassified")
            totals[winner] += delta
            if labels & ELIGIBLE:
                overlap += delta
                if all(o & ELIGIBLE and not (o & {"link", "build_script", "frontend", "mir_check", "mir_built", "borrow", "mir_prepare"})
                       for o in owners):
                    exclusive += delta
        for pid, category, amount in changes[timestamp]:
            active[pid][category] += amount
        previous = now
    totals["unclassified"] += wall - previous
    return dict(wall_us=wall, partition_us=dict(totals), exclusive_us=exclusive, eligible_union_us=overlap)


def replay(units, savings):
    """Recompute finish time preserving observed precedences and idle gaps in seconds.

    Every pair of non-overlapping units retains its order, including resource
    constraints. Also preserve Cargo's earlier metadata releases. No task can
    overlap a previously disjoint task, even with zero-cost code generation.
    """
    incoming = defaultdict(list)
    for u in units:
        for key in ("unblocked_units", "unblocked_rmeta_units"):
            for child in u[key]:
                incoming[child].append(u["i"])
    # Cargo rounds to centiseconds. Use topological order to break ties.
    order = []
    remaining = {u["i"]: u for u in units}
    while remaining:
        ready = [u for i, u in remaining.items() if not remaining.keys() & set(incoming[i])]
        item = min(ready, key=lambda u: u["start"])
        del remaining[item["i"]]
        order.append(item)
    shifted = {}
    for index, unit in enumerate(order):
        release = []
        ready_at = []
        for parent in order[:index]:
            lag = unit["start"] - parent["start"]
            limits = []
            if parent["duration"] <= lag + 1e-8 or unit["i"] in parent["unblocked_units"]:
                limit = min(parent["duration"], max(0, lag))
                limits.append(limit)
            if unit["i"] in parent["unblocked_rmeta_units"]:
                # Recent Cargo reports the frontend/codegen boundary in sections.
                sections = dict(parent.get("sections") or [])
                release_at = parent.get("rmeta_time")
                if release_at is None:
                    release_at = sections["frontend"]["end"]
                limits.append(min(release_at, parent["duration"], max(0, lag)))
            for limit in limits:
                ready_at.append(parent["start"] + limit)
                release.append(shifted[parent["i"]] + limit - savings(parent, limit))
        idle = unit["start"] - max(ready_at, default=0)
        shifted[unit["i"]] = max(release, default=0) + idle
    return max(shifted[u["i"]] + u["duration"] - savings(u, u["duration"]) for u in order)


def schedule(units, data, epoch, eligible=ELIGIBLE):
    """Associate compiler events with Cargo units by crate name and closest start."""
    names = {r["pid"]: r["args"]["name"] for r in data if r["name"] == "process_name"}
    starts = {r["pid"]: (r["args"]["sort_index"] - epoch) / 1e6
              for r in data if r["name"] == "process_sort_index"}
    candidates = defaultdict(list)
    for pid, name in names.items():
        candidates[name].append(pid)
    intervals = defaultdict(list)
    for event in data:
        if event["ph"] == "X" and LOOKUP.get(event["name"]) in eligible:
            t = (event["ts"] - epoch) / 1e6
            intervals[event["pid"]].append((t, t + event["dur"] / 1e6))
    spans = {}
    for unit in units:
        if "(run)" in unit["target"]:
            continue
        name = "build_script_build" if "build-script" in unit["target"] else unit["name"].replace("-", "_")
        pid = min(candidates[name], key=lambda p: abs(starts[p] - unit["start"]))
        candidates[name].remove(pid)
        spans[unit["i"]] = sorted(intervals[pid])

    def saved(unit, limit):
        end = unit["start"] + limit
        frontier = unit["start"]
        total = 0
        for a, b in spans.get(unit["i"], []):
            if a >= end:
                break
            total += max(0, min(b, end) - max(frontier, a))
            frontier = max(frontier, b)
        return total

    observed = replay(units, lambda unit, limit: 0)
    zero_cost = replay(units, saved)
    return round((observed - zero_cost) * 1e6)


def trace(directory, *, sensitivity=False, linked=None):
    cargo = json.loads((directory / "cargo.json").read_text())
    start = json.loads((directory / "flags.json").read_text())["start_ns"] // 1000
    raw = (directory / "timing.html").read_text().split("const UNIT_DATA = ", 1)[1]
    units, _ = json.JSONDecoder().raw_decode(raw)
    scripts = [(round(u["start"] * 1e6), round((u["start"] + u["duration"]) * 1e6))
               for u in units if "(run)" in u["target"]]
    data = json.loads((directory / "chrome_profiler.json").read_text())
    if linked is not None:
        data = [r for r in data if r["pid"] in linked]
        if {r["pid"]: r["args"]["name"] for r in data if r["name"] == "process_name"} != linked:
            raise ValueError(f"{directory}: wrong or missing linked trace")
    events = ((r["pid"], r["ts"] - start, r["ts"] - start + r["dur"], r["name"])
              for r in data if r["ph"] == "X")
    result = timeline(events, scripts, cargo["wall_ns"] // 1000)
    result["replay_saved_us"] = schedule(units, data, start)
    if sensitivity:
        earlier = {"frontend", "mir_check", "mir_built", "borrow", "mir_prepare"}
        for label, eligible in (("earlier", earlier), ("combined", earlier | ELIGIBLE)):
            saved = schedule(units, data, start, eligible)
            if not 0 <= saved < result["wall_us"]:
                raise ValueError(f"{directory}: invalid {label} schedule")
            result[label + "_speedup"] = result["wall_us"] / (result["wall_us"] - saved)
        endpoints = sorted((t, sign) for u in units if "(run)" not in u["target"]
                           and u["duration"] > 0 for t, sign in
                           ((u["start"], 1), (u["start"] + u["duration"], -1)))
        active = peak = 0
        for _, sign in endpoints:
            active += sign
            peak = max(active, peak)
        result["peak_concurrent_units"] = peak
    result["cargo_units"] = len(units)
    result["cargo_edges"] = sum(len(u["unblocked_units"]) + len(u["unblocked_rmeta_units"]) for u in units)
    if not (result["partition_us"].get("object") and result["partition_us"].get("llvm")):
        raise ValueError(f"{directory}: missing LLVM stages or invalid event clock")
    if not 0 <= result["replay_saved_us"] < result["wall_us"]:
        raise ValueError(f"{directory}: invalid schedule")
    result["model_speedup"] = result["wall_us"] / (result["wall_us"] - result["replay_saved_us"])
    return result


def report(timings, traces):
    base = json.loads((timings / "metadata.json").read_text())
    diagnostic = json.loads((traces / "metadata.json").read_text())
    if "candidate" in diagnostic or not (traces / "finished.json").is_file() or any(
        base[k] != diagnostic[k] for k in ("sysroot_sha256", "corpus_sha256", "source_sha256",
                                          "rustc_sha256", "cargo", "linker")
    ):
        raise ValueError("Incomplete traces or inconsistent control")
    profiles = {name: trace(traces / name / "default") for name in corpus.cases()}
    return dict(cases=latency(timings), release=profiles,
                geometric_mean=statistics.geometric_mean(r["model_speedup"] for r in profiles.values()))


if __name__ == "__main__":
    print(json.dumps(report(Path(sys.argv[1]), Path(sys.argv[2])), indent=2))
