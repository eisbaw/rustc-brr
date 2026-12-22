"""Fresh release Cargo builds with isolated rustc_driver children on the four-unit graph."""

import argparse
from contextlib import ExitStack, contextmanager
import hashlib
from itertools import count
import json
import os
from pathlib import Path
import random
import runpy
from statistics import median
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / "candidates"
sys.path.insert(0, str(BASE / "graph-journey"))
journey = SimpleNamespace(**runpy.run_path(str(BASE / "graph-journey/run.py")))
g, d, _, _ = journey.load(BASE / "graph-resident", True)
require = g.require
STAGES = {
    g.XID: [g.XID],
    g.BIAS: [g.BIAS],
    g.LEX: ["project", "encode"],
    g.BIN: ["program"],
}
GRAPH = tuple(
    f"{dev}-{name}{suffix}"
    for dev in ("cpu", "gpu")
    for name in ("pie2", "native")
    for suffix in ("", "-cache")
)
MODES = ("stock", "stock-pass", "stock-cache", *GRAPH)
CACHED = tuple(m for m in MODES if m.endswith("-cache"))


def artifacts(root, row):
    """Match Cargo's selected sources and outputs outside the timed interval."""
    folder = root / "attempts" / row["tag"]
    target = root / "targets" / row["tag"]
    units = {}
    for event in map(json.loads, (folder / "cargo.out").read_text().splitlines()):
        if event["reason"] != "compiler-artifact":
            continue
        name = event["target"]["name"]
        source = Path(event["target"]["src_path"]).resolve(strict=True)
        require(not event["fresh"] and name not in units, (folder, name))
        files = {}
        for path in map(Path, event["filenames"]):
            require(path.resolve(strict=True).is_relative_to(target), path)
            files[str(path)] = dict(
                bytes=path.stat().st_size, sha256=g.p.wrapper.digest(path)
            )
        require(files, (folder, name))
        units[name] = dict(source=str(source), artifacts=files)
    exe = target / "release/compiler"
    require(
        set(units) == set(g.UNITS)
        and units[g.BIN]["artifacts"][str(exe)]["sha256"] == row["binary"],
        folder,
    )
    row.update(
        executable=str(exe),
        units=units,
        artifact_bytes=sum(
            a["bytes"] for u in units.values() for a in u["artifacts"].values()
        ),
    )
    # Raw stock stays unwrapped. Only the diagnostic pass and cached arms have probe counters.
    if "probes" in row:
        row["probe_rustc_starts"] = sum(p["result"] != "hit" for p in row["probes"])
    return folder


def sources(unit, rec, name):
    src = Path(unit["source"])
    (arg,) = [p for p in rec["args"] if p.endswith(".rs")]
    require((Path(rec["cwd"]) / arg).resolve(strict=True) == src, (name, src))
    if "native" not in rec:
        return
    files = rec["sources"]
    siblings = {
        g.XID: ("tables.rs", "tests.rs"),
        g.LEX: ("cursor.rs", "unescape.rs"),
    }.get(name, ())
    expected = {str(src), *[str(src.with_name(n)) for n in siblings]}
    require(
        Path(rec["source"]) == src
        and expected == files.keys()
        and all(
            Path(path).is_absolute() and g.p.wrapper.digest(Path(path)) == digest
            for path, digest in files.items()
        ),
        (name, files),
    )
    raw = json.dumps(
        files, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()
    require(hashlib.sha256(raw).hexdigest() == rec["source_sha256"], (name, files))
    unit.update(
        sources=files,
        source_sha256=rec["source_sha256"],
        source_bytes=sum(Path(path).stat().st_size for path in files),
    )


def stages(folder, row, compiled, *, fused=False):
    """Keep process loads distinct from fresh compiler sessions and probe execs."""
    starts = []
    servers = set()
    for name, expected in STAGES.items():
        if name == g.LEX and fused:
            require(compiled, "fused lexer requires the native driver")
            expected = ["session"]
        rec = g.load(folder / (name + ".json"))
        unit = row["units"][name]
        require(("native" in rec) == compiled, (folder, name))
        sources(unit, rec, name)
        if name != g.BIN:
            path = Path(rec["path"])
            require(
                unit["artifacts"][str(path)]["sha256"] == rec["archive"]
                and unit["artifacts"][str(path.with_suffix(".rmeta"))]["sha256"]
                == rec["metadata"],
                path,
            )
        if compiled:
            require(Path(rec["attempt"]) == folder, (name, folder))
            require(
                all(
                    Path(p).parent == Path(rec["path"]).parent
                    and g.p.wrapper.digest(Path(p)) == digest
                    for p, digest in rec["artifacts"].items()
                )
                and "failed to connect to jobserver"
                not in (folder / "cargo.err").read_text(),
                (folder, name),
            )
            native = rec["native"]
            servers.add(native["server_pid"])
            calls = native["starts"]
            require(
                [v["tag"] for v in calls] == expected
                and all(
                    v["pid"] > 0 and v["pid"] != native["server_pid"] for v in calls
                ),
                native,
            )
        else:
            calls = []
            for tag in expected:
                entry = rec[tag]
                require(
                    entry["code"] == 0 and entry["command"][0] == str(g.p.FORK), entry
                )
                calls.append(dict(tag=tag, elapsed_ns=entry["elapsed_ns"]))
        require(all(v["elapsed_ns"] > 0 for v in calls), calls)
        starts.extend(calls)
        event = row["physical"][name]
        unit.update(
            starts=calls,
            begin_ns=rec["begin_ns"],
            published_ns=rec["end_ns"],
            sent_us=int(event["sent"]),
            worker_begin_us=int(event["begin"]),
            worker_complete_us=int(event["complete"]),
            request_bytes=rec["worker"]["upload_bytes"]
            if name == g.LEX
            else event["upload"],
        )
    if compiled:
        require(
            len(servers) == 1 and len({v["pid"] for v in starts}) == len(starts), folder
        )
        row["server_pid"] = servers.pop()
    initial = [row["units"][n] for n in d.DEPS]
    dispatch = min(u["begin_ns"] for u in initial)
    sent = min(u["sent_us"] for u in initial) * 1000
    begin = min(u["worker_begin_us"] for u in initial) * 1000
    require(
        row["charge_start_ns"] <= dispatch <= sent <= begin <= row["cargo_exit_ns"],
        folder,
    )
    row.update(
        dispatch_to_send_ns=sent - dispatch,
        dispatch_to_worker_ns=begin - dispatch,
        launch_to_worker_ns=begin - row["charge_start_ns"],
        request_bytes=sum(unit["request_bytes"] for unit in row["units"].values()),
        compiler_sessions=len(starts),
        compiler_execs=0 if compiled else len(starts),
        compiler_forks=len(starts) if compiled else 0,
    )


@contextmanager
def worker(native, root, report, mode, label, cold):
    dev = mode.split("-")[0]
    compiled = "native" in mode
    start = g.clock()
    manager = native.service if compiled else g.service
    args = (root, report, label, dev)
    with manager(g, *args) if compiled else manager(*args) as srv:
        ready = g.clock()
        require("GPU_PARALLEL_TABLES" not in srv.settings, label)
        yield srv
    end = g.clock()
    stats = report["services"][label] = dict(
        mode=mode,
        cold=cold,
        worker=srv.stats,
        launch_ns=srv.start,
        ready_ns=ready,
        setup_ns=ready - srv.start,
        before_launch_ns=srv.start - start,
        end_ns=end,
    )
    if compiled:
        stats["compiler"] = srv.native_stats
    require(" tables bytes=" not in (srv.path / "stderr").read_text(), label)


def verify_group(rows):
    g.parity([rows[m] for m in GRAPH])
    require(
        rows["stock-pass"]["binary"]
        == rows["stock-cache"]["binary"]
        == rows["stock"]["binary"],
        "discovery changed stock output",
    )

    def replies(row):
        return [(p["command"], p["reply"]) for p in row["probes"]]

    require(
        all(replies(rows[m]) == replies(rows["stock-pass"]) for m in CACHED),
        "different toolchain replies",
    )
    for name in g.UNITS:
        require(len({r["units"][name]["source"] for r in rows.values()}) == 1, name)
        require(
            len(
                {
                    r["units"][name]["source_sha256"]
                    for m, r in rows.items()
                    if "native" in m
                }
            )
            == 1,
            name,
        )


def summarize(groups):
    values = journey.summary(groups, MODES)
    for mode in GRAPH:
        m = values[mode]

        def mid(f):
            return median(f(r[mode], r) for r in groups)

        for key in (
            "dispatch_to_send",
            "dispatch_to_worker",
            "launch_to_worker",
            "paid_setup",
        ):
            m[key + "_ms"] = mid(lambda r, _: r[key + "_ns"] / 1e6)
        for key in (
            "request_bytes",
            "artifact_bytes",
            "compiler_sessions",
            "compiler_execs",
            "compiler_forks",
        ):
            m[key] = mid(lambda r, _: r[key])
        m["worker_budget_remaining_ms"] = mid(
            lambda r, t: (t["stock"]["total_ns"] / 10 - r["launch_to_worker_ns"]) / 1e6
        )
        m["stage_ms"] = {
            tag: mid(
                lambda r, _: (
                    next(
                        v["elapsed_ns"]
                        for v in r["units"][name]["starts"]
                        if v["tag"] == tag
                    )
                    / 1e6
                )
            )
            for name, tags in STAGES.items()
            for tag in tags
        }
        if "native" in mode:
            prior = mode.replace("native", "pie2")
            m["vs_prior"] = mid(lambda r, t: t[prior]["total_ns"] / r["total_ns"])
            m["vs_prior_saved_ms"] = mid(
                lambda r, t: (t[prior]["total_ns"] - r["total_ns"]) / 1e6
            )
        print(
            mode,
            "ms",
            round(m["total_ms"], 2),
            "10x gap",
            round(m["gap_10x_ms"], 2),
            "dispatch to worker ms",
            round(m["dispatch_to_worker_ms"], 2),
            flush=True,
        )
    return values


def screen(native, root, report, cold, rounds):
    phase = "cold" if cold else "steady"
    rng = random.Random(170 + int(cold))
    ids = count(1)
    groups = report[phase] = []
    with ExitStack() as stack:
        persistent = (
            {}
            if cold
            else {
                m: stack.enter_context(
                    worker(native, root, report, m, phase + "-" + m, False)
                )
                for m in GRAPH
            }
        )
        for i in range(rounds + 1):
            rows = {}
            for mode in rng.sample(MODES, len(MODES)):
                tag = f"{phase}-{i}-{mode}"
                with ExitStack() as one:
                    srv = persistent.get(mode)
                    if cold and mode in GRAPH:
                        srv = one.enter_context(
                            worker(native, root, report, mode, tag, True)
                        )
                    row = rows[mode] = journey.build(
                        g,
                        d,
                        root,
                        report,
                        mode,
                        srv,
                        tag,
                        next(ids),
                        cold,
                        cold or not i,
                    )
                    row["paid_setup_ns"] = row["start_ns"] - row["charge_start_ns"]
                    require(
                        row["total_ns"]
                        == row["paid_setup_ns"] + row["open_ns"] + row["cargo_ns"],
                        tag,
                    )
                    if srv:
                        row["service"] = tag if cold else phase + "-" + mode
                folder = artifacts(root, row)
                if srv:
                    stages(folder, row, "native" in mode)
            verify_group(rows)
            groups.append(rows)
            g.write(root / f"group-{phase}-{i}.json", rows)
        if not cold:
            report["discovery_checks"] = {
                m: d.controls(g.p, root, root / ("cache-" + m), groups[-1][m]["probes"])
                for m in CACHED
            }
    # The driver reports server identity and lifecycle counters on shutdown.
    for group in groups:
        for mode in GRAPH:
            row = group[mode]
            stats = report["services"][row["service"]]
            require(
                stats["ready_ns"] <= row["start_ns"]
                and row["end_ns"] <= stats["end_ns"],
                row["tag"],
            )
            if cold:
                require(row["charge_start_ns"] == stats["launch_ns"], row["tag"])
                row.update(
                    startup_ns=stats["setup_ns"],
                    shutdown_ns=stats["worker"]["shutdown_ns"],
                )
            else:
                row["excluded_startup_ns"] = stats["setup_ns"]
            if "native" in mode:
                require(
                    row["server_pid"] == stats["compiler"]["server_pid"], row["tag"]
                )
    if rounds:
        print(phase, flush=True)
        report[phase + "_medians"] = summarize(groups[1:])


def profile(native, root, report):
    import gpu_profile

    def controller(base, label):
        return native.service(g, root, report, label, "gpu", base=base)

    trace = g.profile(root, report, 2, controller=controller)
    trace["timing"] = gpu_profile.timeline(root, trace)
    g.parity([trace["sample"], report["steady"][-1]["gpu-native"]])
    return trace


def eight(root, report):
    parallel = BASE / "graph-parallel"
    sys.path.insert(0, str(parallel))
    run = runpy.run_path(str(parallel / "run.py"))
    modes = ("stock", "cpu", "cpu-native", "live", "native")
    available = os.sched_getaffinity(0)
    require(len(available) >= 8, "eight CPU budget")
    try:
        os.sched_setaffinity(0, sorted(available)[:8])
        result = run["run_width"](root, report, count(1), 8, modes, False)
    finally:
        os.sched_setaffinity(0, available)
    for mode in ("native", "cpu-native"):
        for sample in (result["cold"][mode], *(s[mode] for s in result["steady"])):
            stats = sample.get("service", result["workers"][mode])
            for row in sample["targets"]:
                row["charge_start_ns"] = row["start_ns"]
                folder = artifacts(root, row)
                stages(folder, row, True)
                require(
                    row["server_pid"] == stats["compiler"]["server_pid"], row["tag"]
                )
    return result


def main(smoke):
    sys.path.insert(0, str(HERE))
    import native

    start = g.clock()
    root, report = g.prepare(False)
    ready = g.clock()
    native.build_tools(g, root, report)
    report.update(
        excluded_setup=dict(
            graph_prepare_ns=ready - start, build_tools_ns=g.clock() - ready
        ),
        services={},
        smoke=smoke,
        protocol=dict(
            prior="94bce4b unindexed schedule rebuilt in this tree",
            seed_cold=171,
            seed_steady=170,
            excluded_warmups=1,
            paired_rounds=0 if smoke else 3,
            denominator="stock",
            diagnostic="stock-pass",
            package="compiler",
            suite_claim=False,
        ),
    )
    require(
        g.c.output(d.DRIVER, "--version") == g.c.worker_sources(),
        "stale discovery driver",
    )
    report["discovery_driver_sha256"] = g.p.wrapper.digest(d.DRIVER)
    if not smoke:
        screen(native, root, report, True, 3)
    screen(native, root, report, False, 0 if smoke else 3)
    g.parity(
        [
            r[m]
            for phase in ("cold", "steady")
            for r in report.get(phase, [])
            for m in GRAPH
        ]
    )
    g.write(root / "measurements.json", report)
    report["controls"] = native.controls(g, root, report)
    if not smoke:
        report["profile"] = profile(native, root, report)
        g.write(root / "single.json", report)
        report["eight"] = eight(root, report)
    g.write(root / "results.json", report)
    print(root / "results.json", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--smoke", action="store_true", help="one unscored steady group plus controls"
    )
    main(**vars(cli.parse_args()))
