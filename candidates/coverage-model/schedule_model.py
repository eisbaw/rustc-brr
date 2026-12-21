"""Model compiler work on the measured dependency schedule. All trace times are µs."""

from collections import Counter, defaultdict
from pathlib import Path
import statistics
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "whole-confirmation"))
import confirm
from confirm import SELECTED, require
import report

STAGES = {"gpu_worker": {"gpu_worker"}, "gpu_pack": {"gpu_pack"},
          "metadata": {"generate_crate_metadata"}, **report.LABELS}
LABEL = {label: stage for stage, names in STAGES.items() for label in names}
ROUNDING_US = 10_000


def rank(rows):
    return sorted(rows, key=lambda r: (-r["marginal_us"], r["graph"], r["package_id"], r["crate"]))


def physical(unit, events, request, origin):
    """Align worker CLOCK_MONOTONIC measurements to the profiling UTC epoch."""
    keys = "sent accepted received begin complete finish".split()
    times = [request[k] - origin for k in keys]
    require(times == sorted(times), f"physical request ordering for {unit['crate']}")
    (lo, hi), = [(a, b) for a, b, label in events if label == "gpu_worker"]
    require(lo <= times[0] <= times[4] <= hi, f"physical request outside {unit['crate']} call")
    unit["worker_us"] = dict(zip(keys, times))


def partition(spans, start, end):
    """One deterministic owner per wall slice across overlapping compiler threads."""
    changes = defaultdict(Counter)
    changes[end] = Counter()
    for a, b, label in spans:
        left, right = max(a, start), min(b, end)
        if left < right:
            changes[left][label] += 1
            changes[right][label] -= 1
    active, result = Counter(), Counter()
    prev = start
    for pos, change in sorted(changes.items()):
        winner = next((name for name in STAGES if active[name]), "unclassified")
        result[winner] += pos - prev
        active.update(change)
        prev = pos
    return dict(result)


def marginal(units, ids, spans=None):
    """Remove whole units or the union of selected spans before each Cargo release."""
    def savings(u, limit):
        if u["i"] not in ids:
            return 0
        if spans is None:
            return limit
        start = round(u["start"]*1e6)
        frontier, end = start, start + round(limit*1e6)
        total = 0
        for a,b in spans[u["i"]]:
            if a >= end:
                break
            total += max(0, min(b, end) - max(frontier, a))
            frontier = max(frontier, b)
        return min(limit, total/1e6)

    before = report.replay(units, lambda *_: 0)
    return round((before - report.replay(units, savings)) * 1e6)


def reduce(units, data, epoch, wall, launch, selected=(), *, worker=None, origin=None):
    """Cargo offsets use epoch. Wall includes launch and any post-unit tail."""
    chosen = [u for u in units if u["crate"] in selected]
    require(sorted(u["crate"] for u in chosen) == sorted(selected), "missing or duplicate selection")
    require(worker is None or set(worker) == set(selected), "wrong physical selection")
    names = {r["pid"]: r["args"]["name"] for r in data if r["name"] == "process_name"}
    events = defaultdict(list)
    for r in data:
        if r["ph"] == "X" and r["name"] in LABEL:
            t = r["ts"] - epoch
            events[r["pid"]].append((t, t + r["dur"], r["name"]))
    spans, all_spans = {}, []
    for u in units:
        lo = round(u["start"]*1e6)
        hi = lo + round(u["duration"]*1e6)
        require(0 <= lo <= hi <= wall-launch+ROUNDING_US, f"unit outside Cargo {u}")
        # Never charge rounding past process exit to the simulated work.
        hi = min(hi, wall-launch)
        require(hi >= lo, f"unit starts after exit {u}")
        u["duration"] = (hi-lo)/1e6
        if u["kind"] == "run":
            local = [(lo, hi, "build_script")]
        else:
            crate, pid = u["crate"], u["pid"]
            require(names.get(pid) == crate, f"missing profile for {crate}, pid {pid}")
            raw = events[pid]
            on_device = worker is not None and crate in selected
            emission = "gpu_worker" if on_device else "LLVM_module_codegen_emit_obj"
            forbidden = "LLVM_module_codegen_emit_obj" if on_device else "gpu_worker"
            emits = [(a,b) for a,b,label in raw if label == emission]
            require(emits and not any(label == forbidden for _,_,label in raw)
                    and all(a <= hi+ROUNDING_US and b >= lo-ROUNDING_US for a,b in emits),
                    f"misaligned or absent {emission} trace for {crate} in {u['package_id']}")
            if on_device:
                physical(u, raw, worker[crate], origin)
            local = [(max(a,lo), min(b,hi), LABEL[label]) for a,b,label in raw if a < hi and lo < b]
        u["partition_us"] = partition(local, lo, hi)
        spans[u["i"]] = sorted((a,b) for a,b,label in local if label in report.ELIGIBLE)
        all_spans.extend(local)
    for u in units:
        key = {u["i"]}
        u.update(marginal_us=marginal(units, key), backend_us=marginal(units, key, spans))
    chosen_ids = {u["i"] for u in chosen}
    compiled = {u["i"] for u in units if u["kind"] != "run"}
    result = dict(units=units, wall_us=wall, launch_us=launch, selected_ids=sorted(chosen_ids),
                  partition_us=partition(all_spans, -launch, wall-launch),
                  selected_units_us=marginal(units, chosen_ids),
                  selected_backend_us=marginal(units, chosen_ids, spans),
                  all_backend_us=marginal(units, compiled, spans),
                  all_compilers_us=marginal(units, compiled))
    require(0 <= result["selected_backend_us"] <= result["selected_units_us"]
            <= result["all_compilers_us"] < wall, "invalid schedule savings")
    return result


def estimate(packages):
    """Compare progressively wider coverage. Uniform fractional cuts retain observed edges."""
    candidates = [dict(u, graph=name) for name in ("generic", "derive-json")
                  for u in packages[name]["units"]
                  if u["kind"] in ("lib", "proc-macro") and u["package_id"].startswith("registry+")]
    ranking = rank(candidates)
    winner = ranking[0]
    for name, row in packages.items():
        selected = set(row["selected_ids"])
        if winner["graph"] == name:
            selected.add(winner["i"])
        row["plus_winner_us"] = marginal(row["units"], selected)
        row["required_us"] = row["wall_us"] / 2
        units = row["units"]
        row["libraries_us"] = marginal(units, {u["i"] for u in units if u["kind"] in ("lib","proc-macro")})
    methods = ["selected_backend", "selected_units", "plus_winner", "libraries",
               "all_backend", "all_compilers"]
    for row in packages.values():
        wall = row["wall_us"]
        row["modeled_speedup"] = {m: wall/(wall-row[m+"_us"]) for m in methods}
    suite = {m: statistics.geometric_mean(r["modeled_speedup"][m] for r in packages.values())
             for m in methods}
    # Recompute the DAG rather than scaling the marginal costs of overlapping units.
    def uniform(f):
        for r in packages.values():
            before = report.replay(r["units"], lambda *_: 0)
            after = report.replay(r["units"], lambda u, t: 0 if u["kind"] == "run" else f*t)
            yield r["wall_us"]/(r["wall_us"]-(before-after)*1e6)
    lo, hi = 0., 1.
    for _ in range(25):
        mid = (lo+hi)/2
        if statistics.geometric_mean(uniform(mid)) >= 2:
            hi = mid
        else:
            lo = mid
    return dict(stock=packages, ranked=ranking, simulated_suite=suite,
                uniform_compiler_fraction_for_2x=hi if suite["all_compilers"] >= 2 else None)
