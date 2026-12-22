"""Offline replay of paired Cargo schedules and edited-client CUDA probes."""

from pathlib import Path
import json
from statistics import median
import sys
import schedule
import lanes
from schedule import CPU, GPU, check
from lexer_image import verify_product, digest
from build_probe import PIN, sha

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "graph-bulk"))
import audit  # noqa: E402
import verify  # noqa: E402
import critical  # noqa: E402

read = verify.read
POOL = [5, 6, 7, 8, 15, 16, 17, 18]
MODES = {"stock", CPU, GPU}


def load(root, selector):
    r = read(root / "results.json")
    drivers = {sha(HERE / "cost_screen.py")}
    if selector == "activity-probe":
        # Initial probe used the same begin/finish. Only the screen's
        # orders() changed, which is never called for edited loads.
        drivers.add("eb255122e59b3cc242a0ad9d9015e141b3ac75b7aed4073c88e20df82d6ad2af")
    check(
        r["driver"] in drivers
        and r["selector"] == selector
        and r["checkout"]["parent"] == PIN
        and r["checkout"]["pristine"]
        and r["affinity"] == POOL
        and r["command"]
        == "cargo build --frozen --jobs 8 --profile release --package compiler --message-format=json-render-diagnostics".split(),
        "experiment identity",
    )
    return r


def executable(root, t):
    path = root / "targets" / t["tag"] / "release" / "compiler"
    check(sha(path) == t["binary"], path)


def phase_screen(root):
    r = load(root, "phase-screen")
    seen, flags, out = set(), {}, {}
    for phase in ("cold", "warm"):
        for width in (1, 8):
            key = f"{phase}-{width}"
            groups = r[key]
            check(len(groups) == 5 and all(set(g) == MODES for g in groups), key)
            for i in (1, 3):
                check(
                    list(groups[i]) == list(reversed(groups[i + 1])), (key, "reversal")
                )
            for i, group in enumerate(groups):
                check(group == read(root / f"{key}-{i}.json"), key)
                previous = 0
                for mode, s in group.items():
                    start = (
                        s["charge_start_ns"]
                        if width == 8
                        else s["targets"][0]["charge_start_ns"]
                    )
                    check(start >= previous, (key, "order"))
                    previous = start + s["through_cargo_ns"]
                    audit.trial(
                        root, r, f"{key}-{i}-{mode}", mode, width, s, seen, flags
                    )
                    for t in s["targets"]:
                        executable(root, t)
                        if mode == GPU:
                            verify_product(root, t)
            summary = critical.summary(groups[1:])
            check(summary == r[key + "-summary"] and summary["low_pressure"], key)
            model = schedule.report(groups[1:])
            remain = {
                k: median(p["gpu"]["remaining_ns"][k] for p in model["pairs"])
                for k in model["median_gpu_savings_ns"]
            }
            out[key] = dict(
                modes={
                    m: {
                        k: v
                        for k, v in row.items()
                        if k
                        in (
                            "wall_ms",
                            "full_psi_us",
                            "runtime_ratio",
                            "worker_union_ms",
                        )
                    }
                    for m, row in summary["modes"].items()
                },
                pairs=[
                    dict(
                        modes={
                            m: dict(
                                wall_ns=s["through_cargo_ns"],
                                through_close_ns=max(t["end_ns"] for t in s["targets"])
                                - max(t["cargo_exit_ns"] for t in s["targets"])
                                + s["through_cargo_ns"],
                                target_ns=[t["total_ns"] for t in s["targets"]],
                            )
                            for m, s in group.items()
                        },
                        gpu_minus_cpu_ns=p["gpu"]["wall_ns"] - p["cpu"]["wall_ns"],
                        gpu_minus_stock_ns=p["gpu"]["wall_ns"] - p["stock_ns"],
                        cpu_remaining_ns=p["cpu"]["remaining_ns"],
                        gpu_remaining_ns=p["gpu"]["remaining_ns"],
                    )
                    for group, p in zip(groups[1:], model["pairs"], strict=True)
                ],
                budget_ns=model["median_budget_ns"],
                median_remaining_ns=remain,
                unmodeled=model["unmodeled"],
                reaches_2x=[
                    k
                    for k, n in remain.items()
                    if not k.startswith("all_")
                    and n <= model["median_budget_ns"]["stock_2x"]
                ],
            )
    return out


def peak(spans):
    value = high = 0
    events = []
    for a, b in spans:
        check(a <= b, "reversed queue")
        if a < b:
            events.extend([(a, 1), (b, -1)])
    for _, step in sorted(events):
        value += step
        high = max(high, value)
    return high


def queues(s):
    spans = []
    for t in s["targets"]:
        for row in t["physical"].values():
            a, b, c, d, e = [
                int(row[k])
                for k in ("sent", "accepted", "received", "begin", "complete")
            ]
            check(
                a <= b <= c <= d <= e and b - a + d - c == row["queue_us"],
                "request clock",
            )
            spans.append((a, d, e))
    return dict(
        peak_outstanding=peak((a, e) for a, d, e in spans),
        peak_sent_not_started=peak((a, d) for a, d, e in spans),
        peak_serving=peak((d, e) for a, d, e in spans),
        max_sent_to_start_us=max(d - a for a, d, e in spans),
        median_sent_to_start_us=median(d - a for a, d, e in spans),
    )


def check_client(root, r, s, seen, flags, trace):
    label = s["label"]
    width = s["width"]
    mode = s["mode"]
    raw = read(root / (label + ".json"))
    cmd = r["command"].copy()
    cmd[cmd.index("--jobs") + 1] = str(max(1, 8 // width))
    check(
        s["command"] == cmd
        and len(s["targets"]) == width
        and all(v == s[k] for k, v in raw.items() if k != "targets")
        and s["start_ns"] + s["through_cargo_ns"]
        == s["last_cargo_exit_ns"]
        == max(t["cargo_exit_ns"] for t in s["targets"]),
        label,
    )
    if mode != "stock":
        service = r["services"][label]
        pin = r["tools"]["variants"][mode]
        slots = "2" if width == 1 else "4"
        command = [pin["worker"], "--serve", slots, "live"]
        if trace:
            command = [
                "nsys",
                "profile",
                "--trace=cuda",
                "--sample=none",
                "--cpuctxsw=none",
                "--export=sqlite",
                "-o",
                "device",
                *command,
            ]
        check(
            service["command"] == command
            and service["mode"] == service["variant"] == mode
            and pin.get("settings", {}).items() <= service["settings"].items()
            and pin["client_sha256"] == r["tools"]["probe"]["hashes"]["client"]
            and service["stats"] == read(root / label / "stats.json")
            and service["settings"].get("GPU_LEXER_TRACE") == ("1" if trace else None)
            and pin["version"] == r["tools"]["probe"]["version"]
            and pin["sha256"] == r["tools"]["probe"]["hashes"][mode.split("-")[0]],
            label,
        )
        verify.verify_slots(root / label, s)
        events = {}
        for line in (root / label / "service.log").read_text().splitlines():
            if line.startswith(("request ", "library ")):
                event = dict(x.split("=", 1) for x in line.split()[1:])
                events[int(event["nonce"])] = event
    for i, (t, batch) in enumerate(zip(s["targets"], raw["targets"], strict=True)):
        tag = f"{label}-{i}"
        folder = root / "attempts" / tag
        check(
            t["tag"] == tag
            and t["bias"] == t["observed"] == i + 2
            and batch == read(folder / "sample.json")
            and batch.pop("total_ns") == t["end_ns"] - t["start_ns"]
            and all(t[k] == v for k, v in batch.items()),
            tag,
        )
        refs = r["edits"][str(i)]
        check(
            refs["bench_input"]
            == {"lib.rs": digest(f"pub const BIAS: u32 = {i + 2};\n".encode())}
            and refs
            == {
                name: {Path(f).name: v for f, v in u["sources"].items()}
                for name, u in t["units"].items()
            },
            tag,
        )
        executable(root, t)
        if mode == "stock":
            continue
        cfg = read(folder / "config.json")
        check(
            cfg["server"] == dict(pid=t["worker_pid"], version=pin["version"])
            and cfg["worker"] == pin["worker"]
            and service["stats"]["compiler"]["server_pid"] == t["server_pid"]
            and t["worker_pid"] == service["stats"]["pid"]
            and cfg["graph_id"] == t["graph_id"]
            and t["service"] == label
            and read(folder / "bench_input.json")["value"] == str(i + 2),
            tag,
        )
        for unit in critical.PARENTS:
            audit.receipt(folder, t, unit, events, seen, refs, flags)
        if mode == GPU:
            verify_product(root, t)
    check(len({t["binary"] for t in s["targets"]}) == width, label)
    if mode != "stock":
        check(
            not events
            and len({t["products"]["bench_input"] for t in s["targets"]}) == width,
            label,
        )


def probe(root):
    r = load(root, "activity-probe")
    check(
        r["cpus"] == POOL
        and r["probe_sha"] == sha(HERE / "probe.py")
        and r["tools"]["probe"]["builder"] == sha(HERE / "build_probe.py"),
        "probe identity",
    )
    seen, flags, out = set(), {}, {}
    files = set()
    for width in (1, 8, 32):
        key = f"{width}-{GPU}"
        trial = r["traces"][key]
        s = trial["sample"]
        group = r["controls"][str(width)]
        check(set(group) == MODES and s["label"] == "trace-" + key, key)
        for mode, plain in group.items():
            check(
                plain["label"] == f"plain-{width}-{mode}"
                and plain["mode"] == mode
                and plain["width"] == width,
                key,
            )
            check_client(root, r, plain, seen, flags, False)
        check_client(root, r, s, seen, flags, True)
        schedule._parity(group)
        schedule._parity(dict(group, **{GPU: s}))
        # No cross-clock durations in the oversubscribed, unscored load.
        # Keep the strict common-clock verifier on both primary widths.
        replay = verify.device_trace if width == 32 else verify.verify_trace
        result = replay(root, r, key, trial, block_bytes=lanes.BLOCK.size)
        timeline = read(root / s["label"] / "timeline.json")
        files.update(f"lanes-{n}.bin" for n in s["lexer_jobs"])
        blocks = lanes.analyze(root, trial, timeline, verify.grids.STAGES)
        spans = sorted((k["start_ns"], k["end_ns"]) for k in timeline["kernels"])
        end = spans[0][0]
        gaps = []
        for a, b in spans:
            if a > end:
                gaps.append(a - end)
            end = max(b, end)
        check(sum(gaps) + result["kernel_ns"] == end - spans[0][0], key)
        out[width] = dict(
            **result,
            diagnostic_only=True,
            common_clock_admitted=not result.get("clock_inversions_ns"),
            kernel_gaps_ns=sum(gaps),
            largest_gap_ns=max(gaps, default=0),
            cross_target_overlap_ns=timeline["cross_target_overlap_ns"],
            transfers=trial["transfers"],
            witness_bytes=trial["witness_bytes"],
            queues={
                m: queues(v) for m, v in {**group, "trace": s}.items() if m != "stock"
            },
            wall_ns={
                m: v["through_cargo_ns"] for m, v in {**group, "trace": s}.items()
            },
            overhead_ns=s["through_cargo_ns"] - group[GPU]["through_cargo_ns"],
            clients_per_cpu=width / len(POOL),
            blocks=blocks,
        )
    check(
        files == {p.name for p in (root / "attempts").glob("lanes-*.bin")},
        "extra or missing witness",
    )
    return out


if __name__ == "__main__":
    phase, load_test = map(Path, sys.argv[1:])
    print(
        json.dumps(
            dict(schedules=phase_screen(phase), probe=probe(load_test)), indent=2
        )
    )
