"""Fresh compiler startup and steady-state paired screens on the eight Cargo bins."""

from contextlib import ExitStack
from pathlib import Path
import json
import random
from statistics import median
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "executable-cargo"))
from workload import BINS, ex, prepare, programs, require
from build import build
from resident import CLIENT, fields

# Keep eight Cargo jobs even when the arena count changes.
SLOTS = dict(
    cpu8=8,
    cpu4=4,
    previous=8,
    overlap=8,
    device=4,
    serial=4,
    managed=4,
    pageable=4,
    packed=4,
)
POLICY = dict(
    previous="device",
    overlap="device",
    device="device",
    serial="managed",
    managed="managed",
    pageable="pageable",
    packed="device",
)
MODES = ["stock", *SLOTS]
COUNT = 3


def service(root, tag, mode, *, trace=False, poison=False, small=False):
    cpu = mode.startswith("cpu")
    srv = ex.Service(
        root / tag,
        slots=1 if small else SLOTS[mode],
        mode="serial" if mode == "serial" else "live",
        warm=mode == "previous" or trace or poison,
        large=not small,
        trace=trace,
        poison=poison,
        executable=ex.FLAT if cpu else ex.check.WORKER,
    )
    if not cpu:
        srv.settings.update(GPU_SOURCE_SCAN="1", GPU_COLD_ARENA=POLICY[mode])
    if mode == "packed":
        srv.settings["GPU_COLD_PACK"] = "1"
    directory = srv.path / "discovery"
    directory.mkdir(mode=0o700)
    srv.env["GPU_DISCOVERY"] = str(directory)
    return srv


def invoke(root, phase, mode, srv, reference, *, cold=False):
    first = cold or phase in ("warmup", "profile", "poison")
    if srv and first:
        require(not any(Path(srv.env["GPU_DISCOVERY"]).iterdir()), mode)
    row = build(root, mode, phase, srv, charge_launch=bool(cold and srv))
    for name in BINS:
        p = row["products"][name]
        require(p["outputs"] == reference[name]["outputs"], (name, mode))
        if srv:
            require(p["digest"] == reference[name]["digest"], (name, mode))
    if srv:
        actions = root / "attempts" / row["tag"] / "actions"
        probes = sorted(
            [
                a
                for path in actions.glob("*.json")
                if (a := json.loads(path.read_text()))["kind"] == "probe"
            ],
            key=lambda a: a["begin_us"],
        )
        require([p["command"][1] for p in probes] == ["-vV", "-", "-vV"], probes)
        require(
            [p["discovery"] for p in probes]
            == (["miss", "miss", "hit"] if first else ["hit"] * 3),
            probes,
        )
    return row


def measured(srv, row):
    record = dict(total_ms=row["total_ns"] / 1e6, cargo_ms=row["wall_ns"] / 1e6)
    if not srv:
        return record
    stats = srv.stats
    req = row["requests"]
    ready = stats["ready_us"]
    require(
        srv.start
        <= stats["begin_us"] * 1000
        <= ready * 1000
        <= min(r["accepted"] for r in req) * 1000,
        row["tag"],
    )
    record.update(
        launch_ns=srv.start,
        ready_us=ready,
        ready_ms=(ready * 1000 - srv.start) / 1e6,
        cargo_start_ms=(row["begin_ns"] - srv.start) / 1e6,
        queue_ms=median(r["queue_us"] for r in req) / 1000,
        first_sent_ms=(min(r["sent"] for r in req) * 1000 - srv.start) / 1e6,
        shutdown_ms=stats["shutdown_ns"] / 1e6,
        maxrss_kib=stats["maxrss_kib"],
        reserved_bytes=int(stats.get("host", stats["device"])),
        slots_used=len({r["slot"] for r in req}),
        span_ms=row["span_us"] / 1000,
    )
    if row["mode"] in POLICY:
        lines = srv.log.read_text().splitlines()
        (arena,) = [fields(l) for l in lines if l.startswith("arena ")]
        (drained,) = [fields(l) for l in lines if l.startswith("drained ")]
        require(arena.pop("policy") == POLICY[row["mode"]], arena)
        record.update({k: int(v) for k, v in (arena | drained).items()})
    return record


def paired(rows):
    times = {m: median(r[m]["total_ms"] for r in rows) for m in MODES}
    ratios = {
        m: median(r[m]["total_ms"] / r["managed"]["total_ms"] for r in rows)
        for m in MODES
    }
    return dict(
        median_ms=times,
        relative_to_managed=ratios,
        relative_to_packed={
            m: median(r[m]["total_ms"] / r["packed"]["total_ms"] for r in rows)
            for m in MODES
        },
        samples=rows,
    )


def overflow(root, mode):
    # Reject a normal large request in an intentionally undersized arena.
    # The same slot must then accept and reproduce a small executable.
    packed = mode == "packed"
    endpoint = service(root, "overflow-" + mode, mode, small=True, poison=True)
    if packed:
        endpoint.settings.update(GPU_WHOLE_LARGE="1", GPU_COLD_OP_LIMIT="1024")
    with endpoint as srv:
        env = ex.check.env_for(srv.path)
        env.update(srv.env, GPU_SSA_MASK=str(ex.MASK))
        outputs = []
        for i, src in enumerate(
            [
                programs.main("f") + "fn f(n: u64) -> u64 { n + 3 }\n",
                programs.models(),
                programs.main("f") + "fn f(n: u64) -> u64 { n + 3 }\n",
            ]
        ):
            p = subprocess.run(
                [CLIENT],
                input=ex.request("tiny", src),
                env=env,
                capture_output=True,
                timeout=40,
            )
            if i == 1 and packed:
                require(
                    not p.returncode
                    and len(p.stdout) == 32
                    and p.stdout[:8] == b"HIR!\x07\0\0\0",
                    p.stderr,
                )
                (srv.path / "diagnostic").write_bytes(p.stdout)
            elif i == 1:
                require(
                    p.returncode
                    and not p.stdout
                    and "whole service arena exhausted"
                    in (srv.path / "stderr").read_text(),
                    p.stderr,
                )
            else:
                require(not p.returncode and p.stdout.startswith(b"\x7fELF"), p.stderr)
                outputs.append(p.stdout)
        require(
            len(srv.completed(3 if packed else 2)) == (3 if packed else 2)
            and outputs[0] == outputs[1],
            "recovery mismatch",
        )


def controls(root, reference):
    for m in ("managed", "packed"):
        overflow(root, m)
        with service(root, "poison-" + m, m, poison=True) as srv:
            invoke(root, "poison", m, srv, reference)
            invoke(root, "reuse", m, srv, reference)
    for m in ("serial", "managed", "packed"):
        with service(root, "profile-" + m, m, trace=True) as srv:
            row = invoke(root, "profile", m, srv, reference)
        trace = ex.trace(srv, row["wall_ns"])
        events = sorted(
            event
            for _, start, end, *_ in trace["kernels"]
            for event in [(start, 1), (end, -1)]
        )
        peak = active = 0
        for _, delta in events:
            active += delta
            peak = max(active, peak)
        trace.update(peak=peak)
        ex.write(root / ("trace-" + m + ".json"), trace)
        print(m, "peak", peak, "overlap_us", trace["overlap_us"])


def run():
    root = prepare("cold-executable", modes=MODES, edit=None, persistent=COUNT)
    rng = random.Random(programs.SEED)
    design = json.loads((root / "design.json").read_text())
    orders = [rng.sample(MODES, len(MODES)) for _ in range(COUNT + 1)]
    design.update(
        slots=SLOTS,
        cold=COUNT,
        policy=POLICY,
        orders=orders,
        primary="managed",
        secondary="packed",
        exclude_first=True,
    )
    ex.write(root / "design.json", design)
    with service(root, "reference", "cpu8") as srv:
        reference = build(root, "cpu8", "reference", srv)["products"]
    # One live service at a time. Pair the repeat with its own cold trial to
    # avoid competition between idle services for memory and CUDA contexts.
    groups = {"cold": [], "persistent": []}
    for i, order in enumerate(orders):
        for rows in groups.values():
            rows.append({})
        for m in order:
            with ExitStack() as stack:
                srv = (
                    stack.enter_context(service(root, f"cold{i}-service-{m}", m))
                    if m != "stock"
                    else None
                )
                cold = invoke(root, f"cold{i}", m, srv, reference, cold=True)
                warm = invoke(root, f"warm{i}", m, srv, reference)
            groups["cold"][-1][m] = measured(srv, cold)
            groups["persistent"][-1][m] = measured(srv, warm)
    summary = {k: paired(rows[1:]) for k, rows in groups.items()}
    for key, results in summary.items():
        print(key, results["median_ms"])
    controls(root, reference)
    ex.write(root / "summary.json", summary)


if __name__ == "__main__":
    run()
