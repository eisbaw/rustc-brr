"""Fresh GX10 compiler-package screen. No timed target survives into a later build."""

import argparse
from contextlib import ExitStack
from itertools import count
import os
from pathlib import Path
import random
import re
import runpy
from statistics import median
import sys
import traceback
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / "candidates"
PREPARED = ("prepared-gnu", "prepared-fused")
GRAPH = ("cpu-pie1", "gpu-pie1", "cpu-pie2", "gpu-pie2")
CACHED = ("stock-cache", "cpu-pie2-cache", "gpu-pie2-cache")
DISCOVERY = ("stock-pass", *CACHED)
MODES = ("stock", *PREPARED, *GRAPH, *DISCOVERY)
SPEC = ("resolved", "gpu", "native")


def load(graph_dir, development):
    # Load the checkout first so all subsequent imports see the verified release compiler.
    checkout = None
    if not development:
        sys.path.insert(0, str(BASE / "lexer-replay"))
        checkout = runpy.run_path(str(BASE / "lexer-replay/run.py"))["checkout"]
        identity = checkout()
    sys.path.insert(0, str(graph_dir))
    graph = SimpleNamespace(**runpy.run_path(str(graph_dir / "run.py")))
    discovery = SimpleNamespace(
        **runpy.run_path(str(BASE / "program-discovery/run.py"))
    )
    return graph, discovery, checkout, identity if checkout else None


def service(g, root, report, prepared, mode, label):
    if mode in PREPARED:
        pie = report["runtime"] if mode == "prepared-fused" else None
        return g.p.session(*prepared, label, [SPEC], pie=pie)
    return g.service(root, report, label, mode.split("-")[0])


def prior(g, prepared, mode, state, tag, cold):
    root, report = prepared
    row = g.p.attempt(root, report, tag, SPEC, state, measure=True, cold=cold)
    folder = root / "attempts" / tag
    if mode == "prepared-fused":
        row.pop("text_bytes", None)
        g.link["archives"](
            g.p, root / "targets" / tag / "release/compiler", folder, row
        )
    row["cargo_exit_ns"] = row["start_ns"] + row["elapsed_ns"]
    row["charge_start_ns"] = row.get("launch_ns", row["start_ns"])
    g.require(row["total_ns"] == row["cargo_exit_ns"] - row["charge_start_ns"], tag)
    g.p.write(folder / "sample.json", row)
    return row


def build(g, d, root, report, mode, srv, tag, ident, cold, first):
    """Charge the graph lease open before Cargo and expose the close separately."""
    discovery = None
    cache_start = None
    if mode == "stock-pass" or mode.endswith("-cache"):
        cache = root / ("cache-" + (tag if cold else mode))
        if mode.endswith("-cache") and first:
            cache_start = g.clock()
            cache.mkdir(mode=0o700)
        discovery = dict(
            RUSTC_WRAPPER=str(d.DRIVER),
            DISCOVERY_TARGET=d.HOST,
            DISCOVERY_SYSROOT=str(g.c.SYSROOT),
            DISCOVERY_CACHE=str(cache) if mode.endswith("-cache") else "",
        )
    row = g.build(
        root,
        report,
        srv,
        tag,
        pie=1 if mode.endswith("pie1") else 2,
        graph_id=ident,
        discovery=discovery,
    )
    start = srv.start if cold and srv else cache_start or row["start_ns"]
    row.update(
        charge_start_ns=start,
        through_close_ns=row["end_ns"] - start,
        elapsed_ns=row["cargo_exit_ns"] - row["start_ns"],
        total_ns=row["cargo_exit_ns"] - start,
        dispatch={},
    )
    g.require(
        row["total_ns"] == row["cargo_ns"] + row["open_ns"] + row["start_ns"] - start,
        tag,
    )
    folder = root / "attempts" / tag
    if discovery:
        # graph-resident uses per-crate JSON receipts instead of .dispatch records.
        d.trace(g.p, folder, row, mode, first)
        if mode.endswith("-cache"):
            g.require({f.name for f in cache.iterdir()} == {"target", "version"}, cache)
    if srv:
        if mode.startswith("cpu"):
            g.require(
                not re.search(
                    "cuda|nvidia", Path(f"/proc/{srv.pid}/maps").read_text(), re.I
                ),
                tag,
            )
        units = {n: g.load(folder / (n + ".json")) for n in g.UNITS}
        row["dispatch"] = {n: r["begin_ns"] for n, r in units.items()}
        row["published_ns"] = {n: r["end_ns"] for n, r in units.items()}
        if discovery:
            calls = [
                g.load(f)["command"]
                for f in folder.glob("discovery-*")
                if g.load(f)["kind"] == "exec"
            ]
            for n, r in units.items():
                g.require(
                    [str(g.c.RUSTC), *r["args"]] in calls
                    and row["wrapper_dispatch"][n] <= r["begin_ns"],
                    (tag, n),
                )
    d.dispatch(g.p, row)
    # Use the same scaled runtime check as the historical fused control.
    before = os.sched_getaffinity(0)
    try:
        os.sched_setaffinity(0, {6})
        row.update(
            g.p.cargo.stock_graph.quality(root / "targets" / tag / "release/compiler")
        )
    finally:
        os.sched_setaffinity(0, before)
    if srv:
        import gpu_profile

        row["host"] = gpu_profile.host_intervals(root, row)
        row.pop("text_bytes", None)
    g.write(folder / "measurement.json", row)
    return row


def summary(groups, names):
    result = {}
    for mode in names:

        def mid(f):
            return median(f(group[mode], group) for group in groups)

        m = result[mode] = dict(
            speedup=mid(lambda r, g: g["stock"]["total_ns"] / r["total_ns"]),
            runtime_ratio=mid(
                lambda r, g: r["runtime_median_ns"] / g["stock"]["runtime_median_ns"]
            ),
        )
        for n in (2, 10):
            m[f"gap_{n}x_ms"] = mid(
                lambda r, g: (r["total_ns"] - g["stock"]["total_ns"] / n) / 1e6
            )
        for key in (
            "total",
            "through_close",
            "cargo",
            "open",
            "close",
            "startup",
            "shutdown",
            "launch_to_first",
            "first",
            "both",
            "probe_exec",
            "probe_wall",
            "runtime_median",
        ):
            if key + "_ns" in groups[0][mode]:
                m[key + "_ms"] = mid(lambda r, g: r[key + "_ns"] / 1e6)
        if mode.startswith("gpu"):
            m["vs_matched_cpu"] = mid(
                lambda r, g: g[mode.replace("gpu", "cpu")]["total_ns"] / r["total_ns"]
            )
        if mode.endswith("-cache"):
            m["vs_cached_stock"] = mid(
                lambda r, g: g["stock-cache"]["total_ns"] / r["total_ns"]
            )
            m["saved_ms"] = mid(
                lambda r, g: (
                    (g[mode.removesuffix("-cache")]["total_ns"] - r["total_ns"]) / 1e6
                )
            )
        if mode in GRAPH or mode.startswith(("gpu-", "cpu-")):
            m["worker_union_ms"] = mid(lambda r, g: r["service_union_us"] / 1000)
            m["phase_ms"] = {
                phase: mid(lambda r, g: r["host"]["phases_ns"][phase] / 1e6)
                for phase in groups[0][mode]["host"]["phases_ns"]
            }
    return result


def cache_failure(report, phase):
    detail = dict(phase=phase, traceback=traceback.format_exc())
    report["discovery_failures"].append(detail)
    print("Discovery excluded, continuing ordinary builds", detail, flush=True)


def screen(g, d, root, report, prepared, cold, rounds):
    phase = "cold" if cold else "steady"
    seed = 165 + int(cold)
    rng = random.Random(seed)
    ids = count(1)
    groups = report[phase] = []
    active = {}
    with ExitStack() as lifetime:
        for i in range(rounds + 1):
            rows = {}
            for mode in rng.sample(MODES, len(MODES)):
                if mode in DISCOVERY and report["discovery_failures"]:
                    continue
                tag = f"journey-{phase}-{i}-{mode}"
                try:
                    with ExitStack() as one:
                        state = None
                        if not mode.startswith("stock"):
                            if cold:
                                state = one.enter_context(
                                    service(g, root, report, prepared, mode, tag)
                                )
                            elif mode not in active:
                                active[mode] = lifetime.enter_context(
                                    service(
                                        g, root, report, prepared, mode, "warm-" + mode
                                    )
                                )
                            state = state or active[mode]
                        if mode in PREPARED:
                            row = prior(g, prepared, mode, state, tag, cold)
                        else:
                            row = build(
                                g,
                                d,
                                root,
                                report,
                                mode,
                                state,
                                tag,
                                next(ids),
                                cold,
                                cold or not i,
                            )
                    if cold and state:
                        stats = state[3] if mode in PREPARED else state.stats
                        row.update(
                            startup_ns=stats["startup_ns"],
                            shutdown_ns=stats["shutdown_ns"],
                        )
                        g.require(
                            row["total_ns"] >= row["startup_ns"] + row["cargo_ns"], tag
                        )
                    rows[mode] = row
                except Exception:
                    if mode not in DISCOVERY:
                        raise
                    cache_failure(report, tag)
            g.parity([rows[m] for m in GRAPH])
            if not report["discovery_failures"]:
                try:
                    g.parity(
                        [
                            rows[m]
                            for m in ("cpu-pie2", "cpu-pie2-cache", "gpu-pie2-cache")
                        ]
                    )
                    g.require(
                        rows["stock-pass"]["binary"]
                        == rows["stock-cache"]["binary"]
                        == rows["stock"]["binary"],
                        phase,
                    )

                    def replies(m):
                        return [(a["command"], a["reply"]) for a in rows[m]["probes"]]

                    for mode in CACHED:
                        g.require(replies(mode) == replies("stock-pass"), mode)
                except Exception:
                    cache_failure(report, phase)
            groups.append(rows)
            g.write(root / f"journey-{phase}-{i}.json", rows)
        if not cold and not report["discovery_failures"]:
            try:
                report["discovery_checks"] = {
                    m: d.controls(
                        g.p, root, root / ("cache-" + m), groups[-1][m]["probes"]
                    )
                    for m in CACHED
                }
            except Exception:
                cache_failure(report, "warm controls")
    if not cold:
        report["persistent_workers"] = {
            m: s.stats for m, s in active.items() if m not in PREPARED
        }


def eight(root, report):
    sys.path.insert(0, str(BASE / "graph-parallel"))
    parallel = runpy.run_path(str(BASE / "graph-parallel/run.py"))
    affinity = sorted(os.sched_getaffinity(0))
    try:
        if len(affinity) < 8:
            raise RuntimeError("eight-target screen requires eight cores")
        os.sched_setaffinity(0, affinity[:8])
        return parallel["run_width"](
            root, report, count(1), 8, ("stock", "cpu", "serial", "live"), False
        )
    finally:
        os.sched_setaffinity(0, affinity)


def main(development, smoke):
    g, d, checkout, pin = load(BASE / "graph-resident", development)
    root, report = g.prepare(False)
    prepared = g.p.setup(original_mir=True, linked=True)
    prior_root, prior_report = prepared
    packages = list(g.g.corpus.cases())
    report.update(
        checkout=pin,
        smoke=smoke,
        prepared_root=prior_root,
        prepared_external_unicode_setup_ns=prior_report["pin_ns"],
        discovery_failures=[],
        coverage=dict(
            packages=packages,
            measured=["compiler"],
            units=g.UNITS,
            profile="release",
            suite_claim=False,
        ),
        screening=dict(
            seed_cold=166,
            seed_steady=165,
            excluded_warmups=1,
            rounds=1 if smoke else 3,
            runtime_limit=1.05,
            prior_static_ratio=3.145,
            prior_fused_ratio=3.239,
            confidence_gate_evaluated=False,
            recommend_default=False,
        ),
    )
    g.require(
        "compiler" in packages
        and len(packages) == 5
        and report["command"] == g.p.cargo.BUILD,
        packages,
    )

    def tools():
        runtime = g.link["runtime"](g.p)
        return dict(
            runtime=runtime,
            libraries=[g.runtime["identity"](Path(v)) for v in runtime.values()],
            workers={
                dev: g.p.wrapper.digest(g.c.ROOT / "runs/graph-resident" / dev)
                for dev in g.p.DEVICES
            },
            backend=g.worker.identity(),
            driver=g.p.wrapper.digest(d.DRIVER) if d.DRIVER.is_file() else None,
        )

    report["tools"] = tools()
    try:
        if os.environ.get("GRAPH_DISCOVERY_BUILD_FAILED"):
            raise RuntimeError("Discovery driver build failed")
        g.require(
            g.c.output(d.DRIVER, "--version") == g.c.worker_sources(),
            "stale discovery driver",
        )
    except Exception:
        cache_failure(report, "driver preflight")
    for cold in (True, False):
        screen(g, d, root, report, prepared, cold, report["screening"]["rounds"])
    g.p.write(prior_root / "results.json", prior_report)
    modes = [m for m in MODES if not report["discovery_failures"] or m not in DISCOVERY]
    for phase in ("cold", "steady"):
        medians = report[phase + "_medians"] = summary(report[phase][1:], modes)
        for mode, values in medians.items():
            print(phase, mode, values, flush=True)
    samples = [
        r[m]
        for phase in ("cold", "steady")
        for r in report[phase]
        for m in modes
        if m.startswith(("cpu-", "gpu-"))
    ]
    g.parity(samples)
    g.write(root / "single-builds.json", report)
    if not smoke:
        sys.path.insert(0, str(HERE))
        import gpu_profile
        import edits

        report["profile"] = gpu_profile.run(g, root, report)
        g.parity([samples[0], *(r["sample"] for r in report["profile"]["traces"])])
        report["edits"] = edits.run(g, root, report)
        try:
            report["width8"] = eight(root, report)
        except Exception:
            report["width8_failure"] = traceback.format_exc()
            print(
                "Independent eight-target replay failed",
                report["width8_failure"],
                flush=True,
            )
    g.require(
        (not checkout or checkout() == pin) and tools() == report["tools"],
        "changed replay inputs",
    )
    g.write(root / "results.json", report)
    print(root / "results.json", flush=True)
    if "width8_failure" in report:
        raise SystemExit(
            "Single-build replay recorded. Independent width-eight trial failed."
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--development", action="store_true")
    cli.add_argument("--smoke", action="store_true")
    main(**vars(cli.parse_args()))
