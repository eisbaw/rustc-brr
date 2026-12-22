"""Fresh GX10 screens. Run in the pinned clean graph-bulk checkout."""

from pathlib import Path
import os
import random
import sys
import hashlib
import subprocess
import runpy
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
activity = SimpleNamespace(**runpy.run_path(str(HERE / "run.py")))

bulk = activity.bulk
check = activity.check
MODES = ("stock", bulk.CPU, bulk.GPU)


def begin(cls=bulk.Bulk):
    os.sched_setaffinity(0, bulk.session.POOL)
    check(os.sched_getaffinity(0) == bulk.session.POOL, "CPU affinity")
    check(
        subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        == activity.PIN,
        "graph-bulk checkout",
    )
    exp = cls()
    print(exp.root, flush=True)
    exp.report.update(
        driver=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        selector="phase-screen",
    )
    return exp


def orders(phase, width):
    rng = random.Random(f"TASK-184/{phase}/{width}")
    yield rng.sample(MODES, len(MODES))
    for _ in range(2):
        order = rng.sample(MODES, len(MODES))
        yield order
        yield order[::-1]


def screen(exp, phase, width):
    key = f"{phase}-{width}"
    rows = exp.report[key] = []
    for i, order in enumerate(orders(phase, width)):
        group = {}
        for mode in order:
            label = f"{key}-{i}-{mode}"
            before = bulk.session.pressure()
            cold = phase == "cold"
            with exp.worker(mode, label, width) as srv:
                if not cold:
                    exp.trial(mode, "prime-" + label, width, srv, first=True)
                    before = bulk.session.pressure()
                s = group[mode] = exp.trial(
                    mode, label, width, srv, cold=cold, first=cold
                )
                s.update(before=before, after=bulk.session.pressure())
            if srv:
                s["rescheduled"] = bulk.critical.schedule(s)
        exp.g.parity(
            [t for m, s in group.items() if m != "stock" for t in s["targets"]]
        )
        rows.append(group)
        exp.g.write(exp.root / f"{key}-{i}.json", group)
        print(
            key,
            i,
            {k: round(v["through_cargo_ns"] / 1e6, 2) for k, v in group.items()},
            flush=True,
        )
    exp.report[key + "-summary"] = bulk.critical.summary(rows[1:])
    exp.g.write(exp.root / f"{key}.partial.json", exp.report)


def finish(exp):
    check(
        exp.checkout() == exp.report["checkout"] and exp.tools() == exp.report["tools"],
        "changed inputs",
    )
    exp.g.write(exp.root / "results.json", exp.report)
    print(exp.root / "results.json", flush=True)


if __name__ == "__main__":
    exp = begin()
    for phase in ("cold", "warm"):
        for width in (1, 8):
            screen(exp, phase, width)
    finish(exp)
