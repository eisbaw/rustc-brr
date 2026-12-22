"""Measure four-unit Cargo graphs with real interleaved lexer requests on GX10."""

import argparse
from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
import random
import runpy
from statistics import median
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-session"))
session = SimpleNamespace(**runpy.run_path(str(HERE.parent / "lexer-session/run.py")))
import placement  # noqa: E402
import grids  # noqa: E402

modes = ("stock", "cpu-indexed", "gpu-indexed", "gpu-slots", "gpu-grouped")
variants = session.replay["variants"]
LEX = grids.LEX


class Experiment(session.Indexed):
    arms = modes
    diagnostic_modes = ("gpu-slots", "gpu-grouped", "gpu-isolation")
    geometry = staticmethod(grids.geometry)

    def __init__(self, args, *, workspace=True):
        self.args = args
        super().__init__(workspace, False, args.pilot, modes=self.arms)

    def tools(self):
        pins = super().tools()
        self.pin_device(pins, HERE, {"slots": "slots", "grouped": "grouped"})
        self.pin_controls(pins)
        return pins

    def pin_device(self, pins, directory, schedules, extra_flags=()):
        path = variants.RUNS / directory.name
        version = self.g.worker.sha(f"{directory.name}/{pins['native']}".encode())
        manifest = (path / "workers.sha256").read_text().splitlines()
        digest = self.g.p.wrapper.digest
        for exe in (path / "gpu", path / "client"):
            self.g.require(
                self.g.c.output(exe, "--version") == version
                and f"{digest(exe)}  {exe.name}" in manifest,
                exe,
            )
        original = pins["variants"]["gpu-indexed"]
        for key, schedule in schedules.items():
            settings = dict(
                GPU_LEXER_SCHEDULE=schedule, GPU_LEXER_WAIT_US=str(self.args.wait_us)
            )
            pins["variants"]["gpu-" + key] = dict(
                original,
                version=version,
                settings=settings,
                worker=str(path / "gpu"),
                sha256=digest(path / "gpu"),
                client=str(path / "client"),
                client_sha256=digest(path / "client"),
                flags=original["flags"]
                + ["GPU_LEXER_COHORT", "--default-stream per-thread", *extra_flags],
                build_sha256=digest(directory / "build.sh"),
            )

    def pin_controls(self, pins):
        # Fault and edited-source controls need a peer in the same grid.
        # Pin their longer collection window independently of all timed arms.
        grouped = pins["variants"]["gpu-grouped"]
        pins["variants"]["gpu-isolation"] = dict(
            grouped, settings=dict(grouped["settings"], GPU_LEXER_WAIT_US="50000")
        )

    @contextmanager
    def worker(self, mode, label, width, trace=False, cancel=False):
        diagnostic = {}
        if mode in self.diagnostic_modes and (trace or cancel):
            diagnostic["GPU_LEXER_TRACE"] = "1"
            if cancel:
                diagnostic["GPU_LEXER_CANCEL_TEST"] = "1"
        with variants.worker(
            self.g,
            session.replay["native"],
            self.parallel,
            self.root,
            self.report,
            mode,
            label,
            width,
            trace,
            diagnostics=diagnostic,
        ) as srv:
            with session.select(srv, True, False):
                yield srv

    def trial(self, mode, tag, width, srv, cold=False, audit=False, *, first=True):
        with ExitStack() as stack:
            if audit:
                masks = stack.enter_context(placement.audit(self.args.cpus, width))
            data = session.sample(
                self,
                mode,
                tag,
                width,
                srv,
                cold,
                audit,
                pool=self.args.cpus,
                fused=True,
                first=first,
            )
            if audit:
                data["cargo_masks"] = masks
        if mode in self.diagnostic_modes:
            grids.bind(
                self.g,
                self.root,
                data,
                mode.split("-")[1],
                geometry_for=self.geometry if mode != "gpu-slots" else grids.geometry,
            )
        return data

    def trace(self, width, mode):
        label = f"trace-{width}-{mode}"
        with self.worker(mode, label, width, True) as srv:
            data = self.trial(mode, label, width, srv)
        data["indexed"] = True
        trace = grids.profile(self.g, data, srv)
        if width == 8 and mode == "gpu-grouped":
            self.g.require(trace["first_block_overlap_ns"] > 0, label)
        ref = self.report[f"warm-{width}"][-1]["cpu-indexed"]["targets"][0]
        self.g.parity([ref, *data["targets"]])
        print(
            label,
            trace["units"][LEX]["launches"],
            "lexer launches",
            trace.get("first_block_overlap_ns"),
            "ns within-grid first-block overlap",
            flush=True,
        )
        return dict(sample=data, metrics=trace)

    def orders(self, width, cold):
        rng = random.Random(1760 + width + int(cold))
        for _ in range(2 if self.args.pilot else 4):
            yield rng.sample(self.arms, len(self.arms))

    def screen(self, width, cold):
        modes = self.arms
        key = ("cold-" if cold else "warm-") + str(width)
        groups = self.report[key] = []
        steady = self.args.residency == "all" and not cold
        with ExitStack() as stack:
            running = (
                {
                    m: stack.enter_context(self.worker(m, f"{key}-{m}", width))
                    for m in modes
                }
                if steady
                else {}
            )
            for i, order in enumerate(self.orders(width, cold)):
                group = {}
                for m in order:
                    label = f"{key}-{i}-{m}"
                    before = session.pressure()
                    with ExitStack() as one:
                        srv = (
                            running[m]
                            if steady
                            else one.enter_context(self.worker(m, label, width))
                        )
                        # With only one worker resident, exclude one fresh
                        # preparation build per launch from the warm result.
                        if not cold and not steady:
                            warm = self.trial(
                                m, "prime-" + label, width, srv, audit=not i
                            )
                            self.g.write(
                                self.root / ("prime-" + label + "-evidence.json"), warm
                            )
                        if not cold:
                            before = session.pressure()
                        sample = self.trial(
                            m, label, width, srv, cold, audit=steady and not i
                        )
                        sample.update(before=before, after=session.pressure())
                        group[m] = sample
                targets = [
                    t for m, s in group.items() if m != "stock" for t in s["targets"]
                ]
                self.g.parity(targets)
                self.g.require(
                    all(
                        t["units"][LEX]["product"]
                        == targets[0]["units"][LEX]["product"]
                        for t in targets
                    ),
                    key,
                )
                groups.append(group)
                self.g.write(self.root / f"{key}-group-{i}.json", group)

        self.summarize(key, groups[1:])

    def summarize(self, key, groups):
        modes = self.arms

        def wall(s):
            return s["through_cargo_ns"] / 1e6

        summary = self.report[key + "-summary"] = dict(
            medians_ms={m: median(wall(h[m]) for h in groups) for m in modes},
            paired_ms_vs_grouped={
                m: median(wall(h[m]) - wall(h["gpu-grouped"]) for h in groups)
                for m in modes
            },
            widths=[
                [len(v) for v in group["gpu-grouped"]["lexer_grids"].values()]
                for group in groups
            ],
        )
        print(key, summary, flush=True)

    def controls(self):
        import isolate

        r = self.report
        r["edited"] = isolate.libraries(self)
        r["cancel"] = isolate.cancel(self, r["edited"])
        isolate.runtime(self, r["edited"])


def main(experiment=Experiment, description=__doc__):
    cli = argparse.ArgumentParser(description=description)
    cli.add_argument(
        "--cpus",
        type=lambda s: set(map(int, s.split(","))),
        default=session.POOL,
        help="comma-separated eight CPU IDs",
    )
    cli.add_argument("--width", nargs="+", type=int, choices=(1, 8), default=[1, 8])
    cli.add_argument("--residency", choices=("single", "all"), default="single")
    cli.add_argument("--wait-us", type=int, default=2000)
    cli.add_argument("--pilot", action="store_true")
    cli.add_argument("--controls-only", action="store_true")
    args = cli.parse_args()
    if not (
        len(args.cpus) == 8
        and args.cpus <= os.sched_getaffinity(0)
        and 1 <= args.wait_us <= 50000
    ):
        cli.error(
            "choose eight available cores and a wait between 1 and 50000 microseconds"
        )
    os.sched_setaffinity(0, args.cpus)
    exp = experiment(args)
    g, r, root = exp.g, exp.report, exp.root
    r.update(
        widths=args.width,
        cpus=sorted(args.cpus),
        residency=args.residency,
        wait_us=args.wait_us,
        warmup=1,
        traces={},
    )
    r["coverage"]["replaced"] = [
        "All native arms use four compiler children, with lexer projection and metadata in a single session."
    ]
    g.write(root / "cohort-plan.json", r)
    (root / "cohort-plan.json").replace(root / "plan.json")
    for width in () if args.controls_only else args.width:
        if not args.pilot:
            exp.screen(width, True)
        exp.screen(width, False)
        for m in exp.arms[2:]:
            r["traces"][f"{width}-{m}"] = exp.trace(width, m)
        g.write(root / f"width-{width}.json", r)
    exp.controls()
    g.require(exp.tools() == r["tools"], "changed worker")
    g.write(root / "results.json", r)
    print(root / "results.json")


if __name__ == "__main__":
    main()
