"""One warp per owner versus one lane, with identical per-slot CUDA streams."""

from pathlib import Path
import random
import runpy
from statistics import median
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "lexer-cohort"
sys.path.insert(0, str(BASE))
cohort = SimpleNamespace(**runpy.run_path(str(BASE / "run.py")))
import grids  # noqa: E402
import kernel_time  # noqa: E402

FLOW = "gpu-dataflow"
SLOTS = "gpu-slots"
PARALLEL = ("inferOwners", "publishAdjustments", "runtimeLocals")
FAULTS = ("swap", "missing", "duplicate", "cycle", "full", "late")


def service(sample):
    return kernel_time.union_ns(
        (int(e["begin"]) * 1000, int(e["complete"]) * 1000)
        for t in sample["targets"]
        for e in [t["physical"][grids.LEX]]
    )


def work(g, sample, path):
    groups = {n: {stage: {} for stage in PARALLEL} for n in sample["lexer_jobs"]}
    for line in (path / "stderr").read_text().splitlines():
        if not line.startswith("lexer_work "):
            continue
        v = g.worker.fields(line)
        rows = groups[int(v["nonce"])][v["stage"]]
        owner = int(v["owner"])
        lanes, parallel, serial = (int(v[k]) for k in ("lanes", "parallel", "serial"))
        g.require(
            owner not in rows and 0 <= lanes <= 32 and min(parallel, serial) >= 0, v
        )
        ordered, elapsed = int(v["serial_ns"]), int(v["elapsed_ns"])
        g.require(0 <= ordered <= elapsed and elapsed > 0, v)
        rows[owner] = dict(
            lanes=lanes,
            parallel=parallel,
            serial=serial,
            ordered_ns=ordered,
            elapsed_ns=elapsed,
        )

    summary = {}
    for stage in PARALLEL:
        rows = []
        for jobs in groups.values():
            by_owner = jobs[stage]
            g.require(set(by_owner) == set(range(74)), (stage, list(by_owner)))
            g.require(
                any(r["lanes"] > 1 and r["parallel"] > 1 for r in by_owner.values()),
                stage,
            )
            rows.extend(by_owner.values())
        serial = sum(r["serial"] for r in rows)
        parallel = sum(r["parallel"] for r in rows)
        ordered = sum(r["ordered_ns"] for r in rows)
        elapsed = sum(r["elapsed_ns"] for r in rows)
        g.require((ordered > 0) == (stage != "publishAdjustments"), stage)
        # Multiple blocks execute at once. This fraction describes aggregate
        # block time in the explicitly instrumented regions, never wall time.
        summary[stage] = dict(
            serial=serial,
            parallel=parallel,
            counted_units={
                "inferOwners": "remaining first frame visits / accepted leaf or method solutions",
                "publishAdjustments": "0 / published adjustments",
                "runtimeLocals": "initial locals / reachable instructions",
            }[stage],
            ordered_block_ns=ordered,
            total_block_ns=elapsed,
            ordered_block_fraction=ordered / elapsed,
            multi_lane=sum(r["lanes"] > 1 for r in rows),
            peak_lanes=max(r["lanes"] for r in rows),
            owners=len(rows),
        )
    g.write(path / "work.json", groups)
    return summary


class Dataflow(cohort.Experiment):
    arms = ("stock", "cpu-indexed", SLOTS, FLOW)
    diagnostic_modes = (SLOTS, FLOW, "gpu-isolation")

    def pin_controls(self, pins):
        self.pin_device(pins, HERE, {"dataflow": "slots"}, ("GPU_LEXER_DATAFLOW",))
        variants = pins["variants"]

        def derivative(name, parent, **settings):
            src = variants[parent]
            variants[name] = dict(src, settings=dict(src["settings"], **settings))

        for mode in (SLOTS, FLOW):
            derivative(mode + "-facts", mode, GPU_LEXER_FACTS="1")
        derivative(
            "gpu-isolation",
            FLOW,
            GPU_LEXER_SCHEDULE="grouped",
            GPU_LEXER_WAIT_US="50000",
        )
        derivative("gpu-edit", "gpu-isolation", GPU_LEXER_FACTS="1")
        for fault in FAULTS:
            derivative("gpu-fault-" + fault, FLOW, GPU_LEXER_FLOW_FAULT=fault)

    @staticmethod
    def geometry(packet):
        expected = grids.geometry(packet)
        for stage in PARALLEL:
            expected[stage] = (expected[stage][0], 32)
        return expected

    def orders(self, width, cold):
        # Exclude one warmup, then balance both position and immediate predecessor.
        rng = random.Random(1770 + width + int(cold))
        names = rng.sample(self.arms, len(self.arms))
        yield rng.sample(names, 4)
        for offset in range(1 if self.args.pilot else 4):
            yield [names[(offset + i) % 4] for i in (0, 1, 3, 2)]

    def trial(self, mode, tag, width, srv, cold=False, audit=False, *, first=True):
        sample = super().trial(mode, tag, width, srv, cold, audit, first=first)
        if not srv:
            return sample
        folder = self.root / "attempts"
        for t in sample["targets"]:
            attempt = folder / t["tag"]
            lib = self.g.load(attempt / "rustc_lexer.json")["worker"]
            self.g.require(not (attempt / "facts.bin").exists(), t["tag"])
            t["lexer_cost"] = {
                k: lib[k]
                for k in (
                    "setup_us",
                    "samples_us",
                    "arena_bytes",
                    "upload_bytes",
                    "terminal_bytes",
                )
            }
            if audit:
                calls, summary = cohort.session.queries.read(attempt, True)
                keys = sorted((name, k, count) for (name, k), count in calls.items())
                self.g.require(
                    self.report.setdefault("provider_keys", keys) == keys, t["tag"]
                )
                self.g.require(
                    self.report.setdefault("hit_counts", summary["hits_by_name"])
                    == summary["hits_by_name"],
                    t["tag"],
                )
                t["query_audit"] = summary
        return sample

    def summarize(self, key, groups):
        def wall(s):
            return s["through_cargo_ns"]

        def gain(g, metric):
            return (metric(g[SLOTS]) - metric(g[FLOW])) / 1e6

        pairs = [dict(wall=gain(h, wall), lexer=gain(h, service)) for h in groups]
        summary = self.report[key + "-summary"] = dict(
            medians_ms={m: median(wall(h[m]) for h in groups) / 1e6 for m in self.arms},
            lexer_ms={
                m: median(service(h[m]) for h in groups) / 1e6 for m in self.arms[1:]
            },
            paired_ms=pairs,
            median_savings_ms={
                k: median(p[k] for p in pairs) for k in ("wall", "lexer")
            },
        )
        print(key, summary, flush=True)

    def trace(self, width, mode):
        result = super().trace(width, mode)
        # A trace adds a per-block witness readback for each launch group.
        # Account for that separately from production traffic.
        sample = result["sample"]
        path = self.root / f"trace-{width}-{mode}"
        timeline = self.g.load(path / "timeline.json")
        launches = timeline["kernels"]
        copies = timeline["activity"]["copies"].copy()
        record_bytes = 48 if mode == FLOW else 32
        witness = 0
        for leader in sample["lexer_grids"]:
            n = record_bytes * sum(
                k["grid"] * k["grid_y"] for k in launches if k["issuer"] == leader
            )
            idx = next(i for i, row in enumerate(copies) if row[2:] == [n, 2])
            copies.pop(idx)
            witness += n
        result["witness_bytes"] = witness
        result["transfers"] = cohort.variants.transfers(
            self.g,
            self.root,
            self.report,
            dict(sample, codegen=False),
            SimpleNamespace(path=path),
            copies,
        )
        if mode == FLOW:
            result["work"] = work(
                self.g, result["sample"], self.root / f"trace-{width}-{mode}"
            )
            print("work", width, result["work"], flush=True)
        return result

    def controls(self):
        import isolate
        import verify_flow

        r, g = self.report, self.g
        r["original"] = verify_flow.original(self, cohort.session.import_generic)
        r["callback"] = verify_flow.callback(self)
        r["edited"] = isolate.libraries(
            self, variants={SLOTS: SLOTS + "-facts", FLOW: "gpu-edit"}, candidate=FLOW
        )
        r["equality"] = [
            verify_flow.compare(self, pair)
            for pair in zip(r["edited"][SLOTS], r["edited"][FLOW], strict=True)
        ]
        r["cancel"] = isolate.cancel(self, r["edited"])
        isolate.runtime(self, r["edited"], FLOW)
        r["refused"] = verify_flow.challenges(
            self, FAULTS, cohort.session.import_generic
        )
        for f in (self.root / "attempts").glob("*/facts.bin"):
            g.require(
                f.parent.name.startswith(("facts-", "edited-gpu-", "callback-gpu-")), f
            )


if __name__ == "__main__":
    cohort.main(Dataflow, __doc__)
