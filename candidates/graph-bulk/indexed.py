"""Measure the unmodified b9b4747 indexed worker from its own prepared checkout.

Invoke by absolute script path with the control checkout as cwd and its own
LEXER_CACHE. Only the measurement scripts below come from the newer checkout.
"""

from contextlib import nullcontext
import hashlib
import os
from pathlib import Path
import random
import runpy
import subprocess
import threading
from statistics import median

BASE = Path(__file__).resolve().parents[1]
SHIM = BASE / "lexer-session/indexed.py"
PLACEMENT = BASE / "lexer-cohort/placement.py"
REVISION = "b9b47475225cde8566d550076df84973490a4bc5"
POOL = {5, 6, 7, 8, 15, 16, 17, 18}
MODES = ("stock", "cpu-indexed", "gpu-indexed")


def drivers():
    return {
        str(path.relative_to(BASE)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (Path(__file__).resolve(), SHIM, PLACEMENT)
    }


def check_checkout():
    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    cwd = Path.cwd()
    cache = Path(os.environ["LEXER_CACHE"]).resolve(strict=True)
    if (
        git("rev-parse", "HEAD") != REVISION
        or Path(git("rev-parse", "--show-toplevel")) != cwd
        or git("status", "--porcelain", "--untracked-files=all")
        or (cwd / "candidates/lexer-session").exists()
        or (cwd / "candidates/graph-bulk").exists()
        or (cwd / "runs").resolve() != cwd / "runs"
        or cache.is_relative_to(cwd)
        or not (cache / "candidate/rust").resolve(strict=True).is_relative_to(cache)
    ):
        raise RuntimeError(("expected isolated indexed checkout and cache", cwd, cache))
    return cache


def orders(key):
    # One discarded group, then randomize a Latin square of three positions.
    rng = random.Random("TASK-181/indexed/" + key)
    warmup = rng.sample(MODES, len(MODES))
    names = rng.sample(MODES, len(MODES))
    return [warmup] + [names[i:] + names[:i] for i in rng.sample(range(3), 3)]


def pressure():
    return dict(
        memory=Path("/proc/pressure/memory").read_text(),
        load=os.getloadavg(),
        free=[
            line
            for line in Path("/proc/meminfo").read_text().splitlines()
            if line.startswith(("MemAvailable:", "SwapFree:"))
        ],
    )


def sample_children(server, stop, seen):
    """Sample forked rustc children of the preloaded host during the excluded prime."""
    children = Path(f"/proc/{server}/task/{server}/children")
    while not stop.wait(0.001):
        for pid in map(int, children.read_text().split()):
            if pid in seen:
                continue
            try:
                seen[pid] = sorted(os.sched_getaffinity(pid))
            except ProcessLookupError:
                continue


def trial(exp, mode, label, width, srv, cold, audit=None):
    measure = exp.single if width == 1 else exp.concurrent
    seen = {}
    if srv:
        server = srv.native_stats["server_pid"]
        for pid in (srv.pid, server):
            exp.g.require(os.sched_getaffinity(pid) == POOL, (label, pid))
    with audit(POOL, width) if audit else nullcontext() as masks:
        if audit and srv:
            stop = threading.Event()
            observer = threading.Thread(
                target=sample_children, args=(server, stop, seen)
            )
            observer.start()
        try:
            row = measure(mode, label, srv, cold, True)
        finally:
            if audit and srv:
                stop.set()
                observer.join()
    if audit:
        row["cargo_masks"] = masks
    if srv:
        row["service"] = srv.path.name
        children = {
            entry["pid"]
            for t in row["targets"]
            for u in t["units"].values()
            for entry in u["starts"]
        }
        exp.g.require(len(children) == 5 * width, ("compiler sessions", label))
        if audit:
            exp.g.require(
                seen.keys() == children and all(set(m) == POOL for m in seen.values()),
                ("compiler masks", label, children - seen.keys(), seen),
            )
            row["child_masks"] = seen
    return row


def screen(exp, width, cold, audit):
    g, r = exp.g, exp.report
    key = ("cold-" if cold else "warm-") + str(width)
    groups = r[key] = []
    for i, order in enumerate(r["orders"][key]):
        group = {}
        for mode in order:
            label = f"{key}-{i}-{mode}"
            before = pressure()
            with exp.worker(mode, label, width) as srv:
                if not cold:
                    prime = trial(
                        exp,
                        mode,
                        "prime-" + label,
                        width,
                        srv,
                        False,
                        audit if not i else None,
                    )
                    g.write(exp.root / ("prime-" + label + "-evidence.json"), prime)
                    before = pressure()
                sample = group[mode] = trial(exp, mode, label, width, srv, cold)
                sample.update(before=before, after=pressure())
        g.parity([t for m in MODES[1:] for t in group[m]["targets"]])
        groups.append(group)
        g.write(exp.root / f"{key}-group-{i}.json", group)
    summary = r[key + "-summary"] = {
        m: median(s[m]["through_cargo_ns"] for s in groups[1:]) / 1e6 for m in MODES
    }
    print(key, "median ms", summary, flush=True)


def trace(exp, replay, width):
    """Keep raw CUPTI rows before joining launch thread and request identities."""
    g, r = exp.g, exp.report
    mode = "gpu-indexed"
    label = f"trace-{width}-indexed"
    with exp.worker(mode, label, width, True) as srv:
        sample = trial(exp, mode, label, width, srv, False)
        sample.update(indexed=True, codegen=False)
        # The historical profile() also tests a codegen binary absent by design.
        # Instead test the actual CPU pin against this live CUDA service.
        try:
            replay["variants"].verify(g, srv, r["tools"]["variants"]["cpu-indexed"])
        except RuntimeError as err:
            if err.args[0][0] != "incorrect live variant":
                raise
            sample["rejected"] = ["cpu-indexed"]
        else:
            raise RuntimeError("live CUDA service accepted as CPU")
    ref = r[f"warm-{width}"][-1][mode]["targets"][0]
    g.parity([ref, *sample["targets"]])
    graph, kernel = replay["trace_graph"], replay["kernel_time"]
    launches = graph.records(srv)
    g.write(srv.path / "launches.json", launches)
    timeline = graph.measure(sample, launches)
    units = kernel.by_unit(timeline["jobs"], timeline["kernels"])
    activity = kernel.activity(srv.path / "device.sqlite")
    g.write(srv.path / "activity.json", activity)
    g.write(
        srv.path / "timeline.json",
        dict(
            **timeline,
            units=units,
            trace_sha256=g.p.wrapper.digest(srv.path / "device.nsys-rep"),
        ),
    )
    return dict(
        sample=sample,
        units=units,
        launches=len(launches),
        transfers=replay["variants"].transfers(
            g, exp.root, r, sample, srv, activity["copies"]
        ),
        **{k: v for k, v in timeline.items() if k not in ("jobs", "kernels")},
    )


def main():
    cache = check_checkout()
    pinned = drivers()
    os.sched_setaffinity(0, POOL)
    if os.sched_getaffinity(0) != POOL:
        raise RuntimeError("incomplete CPU pool")
    indexed = runpy.run_path(str(SHIM))
    audit = runpy.run_path(str(PLACEMENT))["audit"]
    exp = indexed["Indexed"](False, False, False, modes=MODES)
    g, r = exp.g, exp.report
    g.require(
        exp.root.parent == Path.cwd() / "runs" and exp.root.resolve() == exp.root,
        exp.root,
    )
    g.require(g.p.FORK.resolve().is_relative_to(cache), g.p.FORK)
    r.update(
        selector="indexed",
        drivers=pinned,
        residency="single",
        cpus=sorted(POOL),
        widths=[1, 8],
        warmup=1,
        traces={},
        orders={key: orders(key) for key in ("cold-1", "warm-1", "cold-8", "warm-8")},
    )
    r["coverage"]["replaced"] = [
        "Indexed worker with five forked compiler sessions per target"
    ]
    g.write(exp.root / "control-plan.json", r)
    (exp.root / "control-plan.json").replace(exp.root / "plan.json")
    for width in r["widths"]:
        screen(exp, width, True, audit)
        screen(exp, width, False, audit)
        r["traces"][f"{width}-indexed"] = trace(exp, indexed["replay"], width)
        g.write(exp.root / f"width-{width}.json", r)
    g.require(
        check_checkout() == cache
        and drivers() == pinned
        and exp.checkout() == r["checkout"]
        and exp.tools() == r["tools"],
        "changed indexed control",
    )
    g.write(exp.root / "results.json", r)
    print(exp.root / "results.json", flush=True)


if __name__ == "__main__":
    main()
