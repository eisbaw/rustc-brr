"""One real release package from the frozen suite. Each measured target starts empty."""

import argparse
from contextlib import ExitStack
from itertools import count
import os
from pathlib import Path
import random
import runpy
from statistics import median
import sys
from types import SimpleNamespace

import variants

BASE = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(BASE / p)
    for p in ("graph-journey", "graph-native", "graph-parallel", "graph-streams")
]
import edits  # noqa: E402
import gpu_profile  # noqa: E402
import isolation  # noqa: E402
import kernel_time  # noqa: E402
import native  # noqa: E402
import trace_graph  # noqa: E402


def script(candidate):
    return SimpleNamespace(**runpy.run_path(str(BASE / candidate / "run.py")))


class Replay:
    def __init__(self, workspace, baseline_only, pilot):
        self.journey = script("graph-journey")
        g, d, self.checkout, pin = self.journey.load(BASE / "graph-resident", workspace)
        self.g, self.d = g, d
        self.parallel = script("graph-parallel")
        self.records = script("graph-native")
        self.ids = count(1000)
        self.kinds = ("prior",) if baseline_only else ("prior", "indexed", "codegen")
        self.graph = tuple(
            f"{dev}-{kind}" for kind in self.kinds for dev in ("cpu", "gpu")
        )
        self.modes = (
            "stock",
            "stock-pass",
            *self.graph,
            *[m + "-cache" for m in ("stock", *self.graph)],
        )
        self.root, r = g.prepare(False)
        self.report = r
        r.update(
            checkout=pin,
            services={},
            pilot=pilot,
            modes=self.modes,
            coverage=dict(
                packages=list(g.g.corpus.cases()),
                measured=["compiler"],
                suite_claim=False,
                raw_lexer="excluded E-78e7a5e1, 0 of 74 typed",
                units=g.UNITS,
                host=[
                    "Cargo discovery",
                    "rustc_driver projection",
                    "metadata",
                    "program MIR",
                ],
                replaced=[
                    "Python crate wrapper and five compiler execs replaced with Rust wrapper and five forked sessions in indexed and codegen"
                ],
                release=True,
                screening=True,
                runtime_limit=1.05,
                wall_goals=[2, 10],
            ),
            affinity=sorted(os.sched_getaffinity(0)),
            native_tools={},
        )
        g.require(
            len(r["coverage"]["packages"]) == 5
            and "compiler" in r["coverage"]["packages"]
            and r["command"] == g.p.cargo.BUILD,
            r["coverage"],
        )
        if not baseline_only:
            native.build_tools(g, self.root, r)
        r["tools"] = self.tools()
        g.write(self.root / "plan.json", r)

    def tools(self):
        return variants.pins(self.g, self.d, self.graph, self.report["native_tools"])

    def worker(self, mode, label, width, trace=False):
        return variants.worker(
            self.g,
            native,
            self.parallel,
            self.root,
            self.report,
            mode,
            label,
            width,
            trace,
        )

    def concurrent(self, mode, label, srv, cold, first):
        g, d = self.g, self.d
        cached = mode.endswith("-cache")

        def discovery(i):
            path = self.root / f"cache-eight-{label if cold else mode}-{i}"
            if cached and first:
                path.mkdir(mode=0o700)
            return dict(
                RUSTC_WRAPPER=str(d.DRIVER),
                DISCOVERY_TARGET=d.HOST,
                DISCOVERY_SYSROOT=str(g.c.SYSROOT),
                DISCOVERY_CACHE=str(path) if cached else "",
            )

        sample = self.parallel.batch(
            self.root,
            self.report,
            self.ids,
            8,
            mode,
            label,
            srv,
            discovery=discovery if cached or mode == "stock-pass" else None,
        )
        start = (
            (srv.start if srv else sample["preparation_start_ns"])
            if cold
            else sample["start_ns"]
        )
        sample.update(
            charge_start_ns=start, through_cargo_ns=sample["last_cargo_exit_ns"] - start
        )
        for row in sample["targets"]:
            folder = self.root / "attempts" / row["tag"]
            row.update(
                charge_start_ns=row["start_ns"],
                through_close_ns=row["total_ns"],
                total_ns=row["cargo_exit_ns"] - row["start_ns"],
                dispatch={},
                elapsed_ns=row["cargo_exit_ns"] - row["start_ns"],
            )
            if cached or mode == "stock-pass":
                d.trace(g.p, folder, row, mode, first, single_job=True)
            if srv:
                row["host"] = gpu_profile.host_intervals(self.root, row)
                units = {n: g.load(folder / (n + ".json")) for n in g.UNITS}
                row["dispatch"] = {n: rec["begin_ns"] for n, rec in units.items()}
                if cached:
                    calls = [
                        v["command"]
                        for v in map(g.load, folder.glob("discovery-*"))
                        if v["kind"] == "exec"
                    ]
                    for n, rec in units.items():
                        g.require(
                            [str(g.c.RUSTC), *rec["args"]] in calls
                            and row["wrapper_dispatch"][n] <= rec["begin_ns"],
                            (folder, n),
                        )
            d.dispatch(g.p, row)
            variants.bind(g, self.records, self.root, self.report, mode, srv, row)
            before = os.sched_getaffinity(0)
            try:
                os.sched_setaffinity(0, {6})
                quality = g.p.cargo.stock_graph.quality(Path(row["executable"]))
                if srv:
                    quality.pop("text_bytes")
                row.update(quality)
            finally:
                os.sched_setaffinity(0, before)
        return sample

    def single(self, mode, label, srv, cold, first):
        g = self.g
        row = self.journey.build(
            g,
            self.d,
            self.root,
            self.report,
            mode,
            srv,
            label,
            next(self.ids),
            cold,
            first,
        )
        variants.bind(g, self.records, self.root, self.report, mode, srv, row)
        return dict(
            label=label,
            mode=mode,
            width=1,
            through_cargo_ns=row["total_ns"],
            targets=[row],
        )

    def check(self, group, width):
        g = self.g
        for kind in self.kinds:
            g.parity(
                [r for m, x in group.items() if "-" + kind in m for r in x["targets"]]
            )
        for i in range(width):
            rows = {m: x["targets"][i] for m, x in group.items()}
            g.require(
                len({r["binary"] for m, r in rows.items() if m.startswith("stock")})
                == 1,
                "stock mismatch",
            )

            def replies(row):
                return [(p["command"], p["reply"]) for p in row["probes"]]

            g.require(
                all(
                    replies(r) == replies(rows["stock-pass"])
                    for m, r in rows.items()
                    if m.endswith("-cache")
                ),
                "probe mismatch",
            )
            if "gpu-indexed" in rows:
                g.parity([rows["gpu-indexed"], rows["gpu-prior"]])
                g.require(
                    rows["gpu-indexed"]["binary"] != rows["gpu-codegen"]["binary"],
                    "codegen missing",
                )
        if width == 8 and "gpu-indexed" in group:
            for mode in ("gpu-indexed", "cpu-indexed"):
                sample = group[mode]
                lines = sample["indexed_requests"]
                events = [row["physical"][g.XID] for row in sample["targets"]]
                dev = mode.split("-")[0]
                rejected = sample["negative_markers"] = []
                for name, invalid in (
                    ("missing", lines[:-1]),
                    ("duplicate", lines[:-1] + lines[:1]),
                ):
                    try:
                        self.parallel.indexed_requests(invalid, events, dev)
                    except RuntimeError:
                        rejected.append(name)
                    else:
                        raise RuntimeError(("accepted incorrect marker", mode, name))

    def screen(self, width, cold):
        phase = f"w{width}-" + ("cold" if cold else "steady")
        g = self.g
        groups = self.report[phase] = []
        seed = 1730 + width + int(cold)
        rng = random.Random(seed)
        rounds = 1 if self.report["pilot"] else 3
        warmup = 1
        trial = self.single if width == 1 else self.concurrent
        with ExitStack() as stack:
            running = (
                {}
                if cold
                else {
                    m: stack.enter_context(self.worker(m, phase + "-" + m, width))
                    for m in self.modes
                    if not m.endswith("-cache")
                }
            )
            for i in range(rounds + warmup):
                memory = Path("/proc/meminfo").read_text().splitlines()
                self.report.setdefault("environment", {})[phase + "-" + str(i)] = dict(
                    load=os.getloadavg(),
                    affinity=sorted(os.sched_getaffinity(0)),
                    memory=[
                        line
                        for line in memory
                        if line.startswith(("MemAvailable:", "SwapFree:"))
                    ],
                    gpu=g.c.output(
                        "nvidia-smi",
                        "--query-gpu=timestamp,clocks.sm,clocks.max.sm,power.draw,temperature.gpu,utilization.gpu",
                        "--format=csv",
                    ),
                )
                rows = {}
                for mode in rng.sample(self.modes, len(self.modes)):
                    label = f"{phase}-{i}-{mode}"
                    with ExitStack() as one:
                        srv = (
                            one.enter_context(self.worker(mode, label, width))
                            if cold
                            else running[mode.removesuffix("-cache")]
                        )
                        sample = rows[mode] = trial(
                            mode, label, srv, cold, cold or not i
                        )
                        if srv:
                            sample["service"] = srv.path.name
                    g.write(self.root / (label + "-evidence.json"), sample)
                self.check(rows, width)
                groups.append(rows)
        medians = {}
        for m in self.modes:

            def mid(fn):
                return median(fn(group[m], group) for group in groups[warmup:])

            def speedup(other):
                return mid(
                    lambda s, h: h[other]["through_cargo_ns"] / s["through_cargo_ns"]
                )

            data = medians[m] = dict(
                ms=mid(lambda s, h: s["through_cargo_ns"] / 1e6),
                vs_stock=speedup("stock"),
                runtime_ratio=mid(
                    lambda s, h: (
                        median(r["runtime_median_ns"] for r in s["targets"])
                        / median(r["runtime_median_ns"] for r in h["stock"]["targets"])
                    )
                ),
            )
            if m.startswith("gpu"):
                data["vs_cpu"] = speedup(m.replace("gpu", "cpu"))
            if m.endswith("-cache"):
                data["vs_cached_stock"] = speedup("stock-cache")
            for n in (2, 10):
                data[f"gap_{n}x_ms"] = mid(
                    lambda s, h: (
                        (s["through_cargo_ns"] - h["stock"]["through_cargo_ns"] / n)
                        / 1e6
                    )
                )
        self.report[phase + "-summary"] = dict(
            seed=seed, rounds=rounds, warmups=warmup, medians=medians
        )
        print(phase, {m: round(v["ms"], 2) for m, v in medians.items()}, flush=True)
        g.write(self.root / (phase + ".json"), self.report[phase + "-summary"])

    def profile(self, width, kind):
        mode = "gpu-" + kind
        label = f"trace-{width}-{kind}"
        g = self.g
        with self.worker(mode, label, width, True) as srv:
            sample = (self.single if width == 1 else self.concurrent)(
                mode, label, srv, False, True
            )
            sample.update(indexed=kind != "prior", codegen=kind == "codegen")
            if kind == "indexed":
                sample["rejected"] = variants.reject_swaps(g, self.report, srv)
        ref = self.report[f"w{width}-steady"][-1][mode]["targets"][0]
        g.parity([ref, *sample["targets"]])
        measures = trace_graph.measure(sample, trace_graph.records(srv))
        measures["units"] = kernel_time.by_unit(measures["jobs"], measures["kernels"])
        activity = kernel_time.activity(srv.path / "device.sqlite")
        g.write(srv.path / "activity.json", activity)
        g.write(
            srv.path / "timeline.json",
            dict(
                **measures,
                trace_sha256=g.p.wrapper.digest(srv.path / "device.nsys-rep"),
            ),
        )
        return dict(
            sample=sample,
            activity={
                k: v
                for k, v in activity.items()
                if k not in ("api_intervals", "copies")
            },
            launches=len(measures["kernels"]),
            transfers=variants.transfers(
                g, self.root, self.report, sample, srv, activity["copies"]
            ),
            **{k: v for k, v in measures.items() if k not in ("jobs", "kernels")},
        )

    def controls(self):
        g, r, root = self.g, self.report, self.root

        def service(_, folder, config, label, dev):
            g.require(folder == root and config is r and dev == "gpu", label)
            return self.worker("gpu-indexed", label, 1)

        r["isolation"] = isolation.run(g, root, r, service)
        with service(g, root, r, "edit-gpu", "gpu") as srv:
            r["edits"] = {
                case: edits.exercise(g, root, r, srv, case, 2 * i + 1)
                for i, case in enumerate(("leaf", "public", g.LEX, g.XID))
            }
        import probes
        import shutil

        cleanup = shutil.copytree(root / "project", root / "cleanup")
        source = cleanup / "compiler/src/main.rs"
        edits.replace(g, source, "let value =", probes.CLEANUP + "\nlet value =")
        r["cleanup"] = {}
        for mode in ("stock", "gpu-prior", "gpu-indexed", "gpu-codegen"):
            with self.worker(mode, "panic-" + mode, 1) as srv:
                r["cleanup"][mode] = g.build(
                    root,
                    r,
                    srv,
                    "cleanup-" + mode,
                    graph_id=900,
                    project=cleanup,
                    cleanup=True,
                )

    def run(self):
        g, r = self.g, self.report
        traces = r["traces"] = {}
        for width in (1, 8):
            before = os.sched_getaffinity(0)
            try:
                if width == 8:
                    g.require(len(before) >= 8, "eight CPU budget")
                    os.sched_setaffinity(0, sorted(before)[:8])
                if not r["pilot"]:
                    self.screen(width, True)
                self.screen(width, False)
                for kind in self.kinds:
                    traces[f"{width}-{kind}"] = self.profile(width, kind)
                g.write(self.root / f"width-{width}.json", r)
            finally:
                os.sched_setaffinity(0, before)
        r["loader"] = {
            k: g.providers(self.root, r, r["w1-steady"][-1]["gpu-" + k]["targets"][0])
            for k in self.kinds
        }
        if "indexed" in self.kinds:
            self.controls()
        g.require(
            (not self.checkout or self.checkout() == r["checkout"])
            and self.tools() == r["tools"],
            "changed inputs",
        )
        g.write(self.root / "results.json", r)
        print(self.root / "results.json", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--workspace",
        action="store_true",
        help="use the prepared research checkout for development",
    )
    cli.add_argument(
        "--baseline-only",
        action="store_true",
        help="only run the unindexed fallback and stock",
    )
    cli.add_argument(
        "--pilot", action="store_true", help="one unscored steady round and controls"
    )
    Replay(**vars(cli.parse_args())).run()
