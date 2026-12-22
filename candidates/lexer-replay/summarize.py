"""Replay paired clean Cargo builds. Only the first group in each phase is warmup."""
import argparse
import json
from pathlib import Path
import re
from statistics import median

PHASES = ("cold", "steady")
POLICIES = ("typed", "resolved")
MODES = ("stock", "disabled") + tuple(f"{p}-{d}" for p in POLICIES for d in ("cpu", "gpu"))
UNITS = {"bench_input", "unicode_xid", "rustc_lexer", "compiler"}
MS = 1_000_000


def require(ok, *detail):
    if not ok:
        raise ValueError(detail)


def validate(report):
    """Check all rows, including warmup, before pairing any timings."""
    reference = report["cold"][0]["stock"]["output"]
    require(reference and report["pin_ns"] > 0 and report["setup_us"] > 0, "missing controls")
    identities, tags, tickets, texts = {}, set(), set(), set()
    for phase in PHASES:
        require(len(report[phase]) == 4, phase, "expected warmup plus three groups")
        for index, group in enumerate(report[phase]):
            require(set(group) == set(MODES), phase, index, "missing or extra mode")
            for mode, r in group.items():
                tag = r["tag"]
                require(tag not in tags and r["mode"] == mode and r["exit"] == 0, tag, mode)
                tags.add(tag)
                require(len(r["rebuilt"]) == len(UNITS) and set(r["rebuilt"]) == UNITS and
                        r["output"] == reference, tag, "different build graph or program output")
                startup = r["startup_ns"]
                native = "-" in mode
                require(0 < r["cargo_ns"] <= r["elapsed_ns"] and
                        (startup > 0 if native and phase == "cold" else startup == 0), tag, "timing")
                if index:
                    runtimes = r["runtime_ns"]
                    require(len(runtimes) == 6 and min(runtimes) > 0 and
                            median(runtimes[1:]) == r["runtime_median_ns"], tag, "runtime sample")
                dispatch = r["dispatch"]
                if not native:
                    require(not dispatch and "receipt" not in r, tag, "unexpected service")
                    continue
                require(set(dispatch) == UNITS, tag, "unexpected dispatch")
                q = r["receipt"]
                ticket = q["ticket"]
                require(ticket and ticket not in tickets and "compile" not in q, tag, "driver request")
                tickets.add(ticket)
                if "pools" in report:
                    pool = report["pools"][tag if phase == "cold" else phase]
                    require(phase == "steady" or pool["startup_ns"] == startup, tag, "startup charge")
                    require(pool["driver"]["processes"][mode] ==
                            {k:q[k]["pid"] for k in ("project","encode")}, tag, "driver identity")
                start, end = r["start_ns"], r["start_ns"] + r["elapsed_ns"]
                begin, accepted, finished, published = (q[k+"_ns"] for k in
                                                        ("begin", "accepted", "finished", "published"))
                require(start <= min(dispatch.values()) and max(dispatch.values()) <= end and
                        dispatch["rustc_lexer"] == begin < accepted < finished < published <= dispatch["compiler"]
                        and r["service_ns"] == published-begin and r["worker_ns"] == finished-accepted
                        and r["ready_to_consumer_ns"] == dispatch["compiler"]-published,
                        tag, "inconsistent service intervals")
                policy, device = mode.split("-")
                for stage, limit in (("project", accepted-begin), ("encode", published-finished)):
                    step = q[stage]
                    cmd = step["command"]
                    require(step["code"] == 0 and step["pid"] > 0 and 0 < step["elapsed_ns"] <= limit and
                            cmd[cmd.index("--crate-name")+1] == "rustc_lexer", tag, stage)
                extra = q["encode"]["extra"]
                require(extra["RUSTC_GPU_LIBRARY"] == policy and extra["RUSTC_GPU_SOURCE_RLIB"] == "rustc_lexer"
                        and Path(extra["RUSTC_GPU_BACKEND"]).parent.name == policy+"-"+device,
                        tag, "wrong publication policy or device")
                worker = q["worker"]
                require(worker["error"] == 0 and len(worker["bodies"]) == len(set(worker["bodies"])) == 71
                        and len(worker["samples_us"]) == 1 and 0 < worker["samples_us"][0]*1000 <= r["worker_ns"]
                        and 0 < worker["output_bytes"] <= worker["terminal_bytes"] and worker["upload_bytes"] > 0,
                        tag, "worker result")
                require(all(re.fullmatch("[0-9a-f]{64}", s) for s in (q["packet"], q["object"], r["text"])),
                        tag, "missing digest")
                texts.add(r["text"])
                identity = dict(packet=q["packet"], object=q["object"], upload_bytes=worker["upload_bytes"],
                                output_bytes=worker["output_bytes"], terminal_bytes=worker["terminal_bytes"])
                require(identities.setdefault(policy, identity) == identity, tag, "packet or object mismatch")
    require(len(texts) == 1, "different native .text")
    return dict(checked_builds=len(tags), selected_requests=len(tickets), units_per_build=len(UNITS),
                selected_unit="rustc_lexer", eligible_per_enabled_build=1,
                text=next(iter(texts)), identities=identities)


def wall(r):
    return r["elapsed_ns"] + r["startup_ns"]


def compute(r):
    return r["receipt"]["worker"]["samples_us"][0] * 1000


def pair(group, mode):
    """Form differences and ratios within the random-order repetition, before aggregation."""
    r, stock, disabled = group[mode], group["stock"], group["disabled"]
    total, target = wall(r), wall(stock)/2
    metrics = dict(build_ms=total/MS, startup_ms=r["startup_ns"]/MS, cargo_ms=r["cargo_ns"]/MS,
                   speedup_vs_stock=wall(stock)/total, speedup_vs_disabled=wall(disabled)/total,
                   runtime_ms=r["runtime_median_ns"]/MS,
                   runtime_ratio_vs_stock=r["runtime_median_ns"]/stock["runtime_median_ns"],
                   runtime_ratio_vs_disabled=r["runtime_median_ns"]/disabled["runtime_median_ns"],
                   target_ms=target/MS, gap_ms_to_2x=max(0,total-target)/MS)
    if "receipt" not in r:
        return metrics
    q = r["receipt"]
    service, worker, region = r["service_ns"], r["worker_ns"], compute(r)
    project, publish = q["project"]["elapsed_ns"], q["encode"]["elapsed_ns"]
    # Optimistically remove the entire service interval, including any time
    # that another dependency might still require. Keep all other work fixed.
    rest = total-r["startup_ns"]-service
    metrics.update(service_ms=service/MS, worker_ms=worker/MS, compute_ms=region/MS,
                   projection_ms=project/MS, publication_ms=publish/MS,
                   host_projection_publication_ms=(project+publish)/MS,
                   other_service_ms=(service-worker-project-publish)/MS,
                   worker_outside_compute_ms=(worker-region)/MS,
                   service_wall_fraction=service/total, worker_wall_fraction=worker/total,
                   compute_wall_fraction=region/total, host_projection_publication_wall_fraction=(project+publish)/total,
                   pre_service_ms=(q["begin_ns"]-r["start_ns"])/MS,
                   publication_to_consumer_ms=r["ready_to_consumer_ns"]/MS,
                   consumer_dispatch_to_end_ms=(r["start_ns"]+r["elapsed_ns"]-r["dispatch"]["compiler"])/MS,
                   ideal_no_compute_speedup=wall(stock)/(total-region),
                   ideal_no_worker_speedup=wall(stock)/(total-worker),
                   ideal_no_service_ms=rest/MS, ideal_no_service_speedup=wall(stock)/rest,
                   gap_ms_to_2x_after_service=max(0,rest-target)/MS)
    if mode.endswith("-gpu"):
        cpu = group[mode.split("-")[0]+"-cpu"]
        metrics.update(speedup_vs_cpu=wall(cpu)/total, worker_speedup_vs_cpu=cpu["worker_ns"]/worker,
                       compute_speedup_vs_cpu=compute(cpu)/region,
                       runtime_ratio_vs_cpu=r["runtime_median_ns"]/cpu["runtime_median_ns"])
    return metrics


def aggregate(groups, mode):
    pairs = [pair(group,mode) for group in groups]
    result = {k:median(row[k] for row in pairs) for k in pairs[0]}
    result.update(pairs=pairs, builds_per_s=len(groups)*1e9/sum(wall(g[mode]) for g in groups),
                  wins_vs_stock=sum(r["speedup_vs_stock"] > 1 for r in pairs),
                  reached_2x=sum(r["speedup_vs_stock"] >= 2 for r in pairs))
    if "-" in mode:
        w = groups[0][mode]["receipt"]["worker"]
        gpu = mode.endswith("-gpu")
        result.update(upload_bytes=w["upload_bytes"] if gpu else 0,
                      terminal_bytes=w["terminal_bytes"] if gpu else 0,
                      object_bytes=w["output_bytes"])
    return result


def summarize(report):
    coverage = validate(report)
    result = dict(coverage=coverage, placement={},
                  excluded_setup_ms=dict(dependency_pin=report["pin_ns"]/MS, core_inventory=report["setup_us"]/1000),
                  interpretation=[
                      "Three paired repetitions after warmup. Latencies and ratios are medians of paired samples.",
                      "Wall time includes fresh native service startup in cold. Both phases exclude dependency pinning and initial core inventory.",
                      "Builds per second divides completed builds by summed build wall time. It measures serial throughput.",
                      "Speedup is baseline wall divided by candidate wall. Runtime ratios divide program time by baseline program time.",
                      "Compute is a host-timed region inside the worker, including buffer resets and GPU transfers when applicable.",
                      "Projection and publication measure host driver calls. The service also validates files and installs the archive.",
                      "Ideal no-service speedup removes startup and the entire selected interval while holding other work fixed. It is an optimistic bound.",
                      "Only rustc_lexer uses the service. Dispatch starts alone cannot establish overlapping work or GPU occupancy.",
                      "Placement reports the paired wall winner and compute winner separately. Three repetitions are exploratory."])
    if "pools" in report:
        result["excluded_setup_ms"]["steady_pool"] = report["pools"]["steady"]["startup_ns"]/MS
    for phase in PHASES:
        groups = report[phase][1:]
        rows = result[phase] = {m:aggregate(groups,m) for m in MODES}
        placement = result["placement"][phase] = {}
        for policy in POLICIES:
            gpu = rows[policy+"-gpu"]
            ratio = gpu["speedup_vs_cpu"]
            region = gpu["compute_speedup_vs_cpu"]
            placement[policy] = dict(prefer="gpu" if ratio > 1 else "cpu" if ratio < 1 else "tie",
                prefer_compute="gpu" if region > 1 else "cpu" if region < 1 else "tie",
                gpu_wins=sum(r["speedup_vs_cpu"] > 1 for r in gpu["pairs"]),
                speedup_vs_cpu=ratio, compute_speedup_vs_cpu=gpu["compute_speedup_vs_cpu"],
                gpu_meets_2x=gpu["speedup_vs_stock"] >= 2,
                gpu_ideal_without_service_meets_2x=gpu["ideal_no_service_speedup"] >= 2)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path)
    print(json.dumps(summarize(json.loads(cli.parse_args().report.read_bytes())), indent=2, allow_nan=False))
