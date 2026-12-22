"""One startup-inclusive and three persistent paired Cargo trials, plus independent traces."""

from contextlib import ExitStack, nullcontext
import random
import shutil
from statistics import median

from workload import BINS, EDIT, MODES, NATIVE, DRIVER, prepare, mutate, ex, require
from build import build


def compare(group):
    for name, reference in group["stock"]["products"].items():
        products = {m: group[m]["products"][name] for m in MODES}
        require(
            all(p["outputs"] == reference["outputs"] for p in products.values()), name
        )
        require(len({products[m]["digest"] for m in NATIVE}) == 1, name)


def stats(group):
    ms = {m: g["total_ns"] / 1e6 for m, g in group.items()}
    return dict(ms=ms, ratios={m: t / ms["gpu"] for m, t in ms.items()})


def profile(root, mode, baseline):
    with ex.service(root / ("profile-" + mode), mode, 8, True) as srv:
        row = build(root, mode, "profile", srv)
        for n in BINS:
            require(row["products"][n]["digest"] == baseline[n]["digest"], n)
    data = ex.trace(srv, row["wall_ns"])
    events = []
    for _, start, end, *_ in data["kernels"]:
        events.extend([(start, 1), (end, -1)])
    active = peak = 0
    for _, delta in sorted(events):
        active += delta
        peak = max(active, peak)
    ex.write(root / ("trace-" + mode + ".json"), data)
    return dict(
        peak=peak,
        overlap_us=data["overlap_us"],
        union_ns=data["kernel_union_ns"],
        totals_ns=data["totals_ns"],
        fraction=data["fraction"],
    )


def freshness(root, baseline):
    # Timestamp only isolated disposable copies, leaving built tools intact.
    driver = root / "driver"
    worker = root / "worker"
    shutil.copy2(DRIVER, driver)
    shutil.copy2(ex.check.WORKER, worker)
    with ex.Service(
        root / "invalidation", slots=8, large=True, warm=True, executable=worker
    ) as srv:
        for i, path in enumerate([None, driver, worker]):
            if path:
                path.touch()
            row = build(
                root,
                "gpu",
                "fresh" + str(i),
                srv,
                driver=driver,
                reuse="fresh0" if path else None,
            )
            for name in BINS:
                require(
                    row["products"][name]["digest"] == baseline[name]["digest"], name
                )
            build(
                root,
                "gpu",
                "idle" + str(i),
                srv,
                driver=driver,
                reuse="fresh0",
                expected=(),
            )


def run():
    root = prepare()
    rng = random.Random(ex.programs.SEED)
    groups = {"cold": {}}
    # Charge each cold build with its own first service start. No service
    # from another trial is still reserving device memory at this point.
    for m in rng.sample(MODES, len(MODES)):
        with (
            ex.service(root / ("cold-" + m), m, 8) if m in NATIVE else nullcontext()
        ) as srv:
            groups["cold"][m] = build(root, m, "cold", srv, cold=True)
    compare(groups["cold"])
    with ExitStack() as stack:
        services = {}
        for phase in ("warmup", "0", "1", "2"):
            batch = groups[phase] = {}
            for m in rng.sample(MODES, len(MODES)):
                if phase == "warmup":
                    services[m] = stack.enter_context(
                        ex.service(root / m, m, 8) if m in NATIVE else nullcontext()
                    )
                batch[m] = build(root, m, phase, services[m])
            compare(batch)
        for phase in ("noop", "edited", "invalid", "repair", "clean"):
            if phase in ("noop", "clean"):
                expected = ()
            else:
                mutate(root, phase)
                expected = (EDIT,)
            batch = groups[phase] = {
                m: build(root, m, phase, services[m], reuse="2", expected=expected)
                for m in MODES
            }
            compare(batch)
            if phase in ("edited", "repair"):
                for m in MODES:
                    orig = groups["2"][m]["products"][EDIT]["outputs"]
                    require(
                        (batch[m]["products"][EDIT]["outputs"] != orig)
                        == (phase == "edited"),
                        phase,
                    )
    baseline = groups["cold"]["gpu"]["products"]
    for phase in ("warmup", "0", "1", "2", "repair"):
        for mode in NATIVE:
            for name, p in groups[phase][mode]["products"].items():
                require(
                    p["digest"] == baseline[name]["digest"],
                    ("native binary drift", phase, mode, name),
                )
    freshness(root, baseline)
    traces = {m: profile(root, m, baseline) for m in ("serial", "gpu")}
    samples = [stats(groups[str(i)]) for i in range(3)]
    result = dict(
        cold=stats(groups["cold"]),
        samples=samples,
        traces=traces,
        warm_ms={m: median(s["ms"][m] for s in samples) for m in MODES},
        paired={m: median(s["ratios"][m] for s in samples) for m in MODES},
        edits={
            k: stats(groups[k])
            for k in ("noop", "edited", "invalid", "repair", "clean")
        },
    )
    ex.write(root / "summary.json", result)
    print(result, flush=True)


if __name__ == "__main__":
    run()
