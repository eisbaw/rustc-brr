"""Fresh GX10 Cargo targets under ordinary and matched cached discovery."""

import os
from pathlib import Path
import random
import runpy
import sys
from types import SimpleNamespace

import admission
import critical

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path[:0] = [str(BASE / n) for n in ("lexer-dataflow", "lexer-cohort")]
flow = runpy.run_path(str(BASE / "lexer-dataflow/run.py"))
session = flow["cohort"].session
CPU = "cpu-indexed"
GPU = flow["FLOW"]
SLOTS = flow["SLOTS"]
MODES = (
    "stock",
    "stock-pass",
    CPU,
    SLOTS,
    GPU,
    "stock-cache",
    CPU + "-cache",
    GPU + "-cache",
)
PHASES = ("warm-1", "cold-1", "warm-8", "cold-8")


def orders(phase):
    rng = random.Random("TASK-181/bulk/" + phase)
    # Reverse each independent order to balance early/late positions.
    rows = [rng.sample(MODES, len(MODES))]
    for _ in range(2):
        order = rng.sample(MODES, len(MODES))
        rows.extend([order, order[::-1]])
    return rows


class Bulk(flow["Dataflow"]):
    arms = MODES

    def __init__(self):
        args = SimpleNamespace(
            pilot=False, cpus=session.POOL, wait_us=2000, residency="single"
        )
        super().__init__(args, workspace=False)

    def verify_group(self, group, width):
        g = self.g
        native = [
            t
            for k, s in group.items()
            if not k.startswith("stock")
            for t in s["targets"]
        ]
        g.parity(native)
        products = [t["units"][g.LEX]["product"] for t in native]
        g.require(all(p == products[0] for p in products), "changed lexer products")
        for i in range(width):
            targets = {k: s["targets"][i] for k, s in group.items()}
            g.require(
                len({t["binary"] for k, t in targets.items() if k.startswith("stock")})
                == 1,
                "changed stock binary",
            )

            def replies(t):
                return [(p["command"], p["reply"]) for p in t["probes"]]

            ref = replies(targets["stock-pass"])
            for mode, t in targets.items():
                if mode.endswith("-cache"):
                    g.require(replies(t) == ref, ("different probe responses", mode))
        for k, s in group.items():
            if not k.startswith("stock"):
                s["rescheduled"] = critical.schedule(s)

    def screen(self, width, cold):
        key = ("cold-" if cold else "warm-") + str(width)
        g, r = self.g, self.report
        groups = r[key] = []
        for i, order in enumerate(r["orders"][key]):
            group = {}
            for mode in order:
                label = f"{key}-{i}-{mode}"
                before = session.pressure()
                with self.worker(mode, label, width) as srv:
                    if not cold:
                        # Keep a discovery cache per mode and target index. Its
                        # first use is excluded. No target artifacts are reused.
                        prime = self.trial(
                            mode, "prime-" + label, width, srv, audit=not i, first=not i
                        )
                        g.write(
                            self.root / ("prime-" + label + "-evidence.json"), prime
                        )
                        before = session.pressure()
                    s = group[mode] = self.trial(
                        mode, label, width, srv, cold, first=cold
                    )
                    s.update(before=before, after=session.pressure())
            self.verify_group(group, width)
            groups.append(group)
            g.write(self.root / f"{key}-group-{i}.json", group)
            print(
                key,
                i,
                "wall ms",
                {k: round(s["through_cargo_ns"] / 1e6, 2) for k, s in group.items()},
                flush=True,
            )
        r[key + "-summary"] = critical.summary(groups[1:])

    def run(self, outcomes):
        g, r, root = self.g, self.report, self.root
        r.update(
            selector="graph-bulk",
            prior=outcomes,
            orders={k: orders(k) for k in PHASES},
            widths=[1, 8],
            warmup=1,
            traces={},
            residency="single",
            cpus=sorted(session.POOL),
            psi_limit_us=critical.MAX_FULL_US,
            pressure_policy="Retain every sample. Withhold paired interpretation above full PSI limit in any measured trial.",
            primary=GPU,
            matched_cpu=CPU,
            cores={
                n: {
                    k: int(Path(f"/sys/devices/system/cpu/cpu{n}/{k}").read_text())
                    for k in ("cpu_capacity", "cpufreq/cpuinfo_max_freq")
                }
                for n in sorted(session.POOL)
            },
        )
        coverage = r["coverage"]
        coverage.update(
            raw_lexer=outcomes["178"]["decision"],
            unsupported=[
                k for k in coverage["packages"] if k not in coverage["measured"]
            ],
            replaced=[
                "Four compiler children with fused host lexer projection and metadata. CUDA runs inference, MIR construction, AArch64 emission and the restricted executable link."
            ],
            eligible_for_suite_claim=False,
        )
        g.write(root / "bulk-plan.json", r)
        (root / "bulk-plan.json").replace(root / "plan.json")
        for width in r["widths"]:
            self.screen(width, False)
            self.screen(width, True)
            for mode in (SLOTS, GPU):
                r["traces"][f"{width}-{mode}"] = self.trace(width, mode)
            g.write(root / f"width-{width}.json", r)
        # Reuse the stock imports, actual interrupted Cargo, publication
        # retry, stale inputs, edits and panic probes on the selected worker.
        session.controls(self, mode=GPU, reference=GPU, group="warm-1")
        g.require(
            self.checkout() == r["checkout"]
            and self.tools() == r["tools"]
            and admission.verify() == outcomes,
            "changed replay inputs",
        )
        r["low_pressure"] = all(r[p + "-summary"]["low_pressure"] for p in PHASES)
        g.write(root / "results.json", r)
        print(root / "results.json", flush=True)


if __name__ == "__main__":
    outcomes = admission.verify()
    os.sched_setaffinity(0, session.POOL)
    if os.sched_getaffinity(0) != session.POOL:
        raise SystemExit("incomplete CPU pool")
    Bulk().run(outcomes)
