"""Reconcile the frozen Cargo screen with the original host and worker records."""

import hashlib
import json
from pathlib import Path
import runpy
from statistics import median

import critical
from critical import check

host_intervals = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "graph-journey/gpu_profile.py")
)["host_intervals"]


def read(path):
    return json.loads(path.read_bytes())


def requests(root, report, label, mode, width):
    """Bind the requested mode to the actual worker and its physical requests."""
    service = report["services"][label]
    variant = mode.removesuffix("-cache")
    pin = report["tools"]["variants"][variant]
    stats = read(root / label / "stats.json")
    lines = (root / label / "service.log").read_text().splitlines()
    slots = "2" if width == 1 else "4"
    check(
        service["mode"] == mode
        and service["variant"] == variant
        and service["stats"] == stats
        and stats["slots"] == slots
        and service["command"] == [pin["worker"], "--serve", slots, "live"]
        and pin["dev"] == mode.split("-")[0]
        and pin.get("settings", {}).items() <= service["settings"].items()
        and lines[0] == f"listening pid={stats['pid']} version={pin['version']}",
        (label, "wrong worker"),
    )
    events = {}
    for line in lines:
        if line.startswith(("request ", "library ")):
            event = dict(token.split("=", 1) for token in line.split()[1:])
            nonce = int(event["nonce"])
            check(nonce not in events, (label, "duplicate worker log", nonce))
            events[nonce] = event
    # A warm worker also served one prime on a separate target tree.
    builds = width * (2 if label.startswith("warm-") else 1)
    check(len(events) == builds * len(critical.PARENTS), label)
    return events


def receipt(folder, target, unit, events, seen, originals, flags):
    tag = target["tag"]
    record = read(folder / f"{unit}.json")
    u = target["units"][unit]
    event = target["physical"][unit]
    nonce = int(event["nonce"])
    check(
        nonce not in seen and nonce in events,
        (tag, unit, "duplicate or unknown request", nonce),
    )
    seen.add(nonce)
    raw = events.pop(nonce)
    check(
        raw == {k: str(v) for k, v in event.items() if k != "queue_us"}
        and record["graph_id"] == target["graph_id"]
        and Path(record["attempt"]).name == tag
        and record["native"]
        == dict(server_pid=target["server_pid"], starts=u["starts"])
        and record["begin_ns"] == u["begin_ns"]
        and record["end_ns"] == u["published_ns"],
        (tag, unit, "request ownership", nonce),
    )
    if unit == "rustc_lexer":
        check(
            nonce == u["worker_nonce"] == record["library_nonce"] and raw["tag"] == tag,
            tag,
        )
        for key, name in (("packet", "input.qin"), ("object", "native.o")):
            check(
                hashlib.sha256((folder / name).read_bytes()).hexdigest()
                == record[key]
                == u["product"][key],
                (tag, name),
            )
    elif unit == "compiler":
        check(
            record["product"] == raw["object"] and record["binary"] == target["binary"],
            tag,
        )
    else:
        check(record["nonce"] == nonce, (tag, unit))
    source = {Path(path).name: h for path, h in record["sources"].items()}
    # Fresh target directories vary. Compare every other rustc argument verbatim.
    args = [arg.replace(f"/targets/{tag}/", "/targets/") for arg in record["args"]]
    check(
        source == originals[unit]
        and len(source) == len(record["sources"])
        and all(record[k] == u[k] for k in ("source", "sources", "source_sha256"))
        and args[:2] == ["--crate-name", unit]
        and [args[i + 1] for i, v in enumerate(args) if v == "-C"][:3]
        == ["opt-level=3", "embed-bitcode=no", "codegen-units=16"]
        and flags.setdefault(unit, args) == args,
        (tag, unit, "changed sources or rustc arguments"),
    )


def trial(root, report, label, mode, width, sample, seen, flags):
    native = not mode.startswith("stock")
    cold = label.startswith("cold-")
    targets = sample["targets"]
    check(
        sample["label"] == label
        and sample["arm"] == sample["mode"] == mode
        and len(targets) == width == sample["width"],
        label,
    )
    if native:
        events = requests(root, report, label, mode, width)
        service = report["services"][label]
        variant = mode.removesuffix("-cache")
        pin = report["tools"]["variants"][variant]
    if width == 8:
        batch = read(root / f"{label}.json")
        command = report["command"].copy()
        command[command.index("--jobs") + 1] = "1"
        check(batch["command"] == sample["command"] == command, label)
        start = batch["preparation_start_ns"] if cold else batch["start_ns"]
        if native and cold:
            start = service["launch_ns"]
        check(start == sample["charge_start_ns"], (label, "batch clock"))
    else:
        start = read(root / "attempts" / label / "measurement.json")["charge_start_ns"]
        if native and cold:
            check(start == service["launch_ns"], label)
    for i, t in enumerate(targets):
        tag = label if width == 1 else f"{label}-{i}"
        folder = root / "attempts" / tag
        raw = read(folder / "sample.json")
        # Raw samples include lease close. The timed interval stops at Cargo exit.
        check(raw.pop("total_ns") == t["end_ns"] - t["start_ns"], (tag, "lease close"))
        if width == 1:
            check(
                read(folder / "measurement.json")["runtime_ns"] == t["runtime_ns"], tag
            )
        check(
            t["tag"] == tag
            and all(t[k] == v for k, v in raw.items())
            and len(t["runtime_ns"]) == 6
            and min(t["runtime_ns"]) > 0
            and t["charge_start_ns"] == (start if width == 1 else t["start_ns"])
            and t["start_ns"] + t["cargo_ns"] + t["open_ns"] == t["cargo_exit_ns"]
            and median(t["runtime_ns"][1:]) == t["runtime_median_ns"]
            and t["total_ns"] == t["cargo_exit_ns"] - t["charge_start_ns"],
            (tag, "Cargo receipt"),
        )
        if native:
            config = read(folder / "config.json")
            check(
                t["variant"] == variant
                and t["service"] == label
                and t["server_pid"] == service["stats"]["compiler"]["server_pid"]
                and config["worker"] == pin["worker"]
                and config["graph_id"] == t["graph_id"]
                and t["worker_pid"] == service["stats"]["pid"]
                and config["server"]
                == dict(pid=t["worker_pid"], version=pin["version"])
                and service["ready_ns"]
                <= t["start_ns"]
                < t["cargo_exit_ns"]
                <= service["end_ns"],
                (tag, "worker identity"),
            )
            for unit in critical.PARENTS:
                receipt(
                    folder, t, unit, events, seen, report["original_sources"], flags
                )
            spans = [
                (int(e["begin"]), int(e["complete"])) for e in t["physical"].values()
            ]
            check(
                critical.union(spans) == t["service_union_us"]
                and host_intervals(root, t) == t["host"],
                (tag, "host phases"),
            )
    check(
        max(t["cargo_exit_ns"] for t in targets) - start == sample["through_cargo_ns"],
        (label, "wall"),
    )
    if native:
        check(
            all(int(v["complete"]) * 1000 <= start for v in events.values()),
            (label, "unclaimed service"),
        )
        check(
            critical.schedule(sample) == sample["rescheduled"],
            (label, "service union or critical path"),
        )


def check_groups(root: Path, report: dict):
    """Replay the recorded schedule without CUDA, relying only on retained files."""
    plan = read(root / "plan.json")
    check(
        all(report[k] == v for k, v in plan.items() if k not in ("services", "traces")),
        "changed plan",
    )
    seen = set()
    flags = {}
    builds = 0
    phases = {}
    maximum = 0
    for phase, orders in plan["orders"].items():
        width = int(phase[-1])
        groups = report[phase]
        check(len(groups) == len(orders) == 5, phase)
        for i, group in enumerate(groups):
            check(list(group) == orders[i], (phase, i, "changed order"))
            for mode, sample in group.items():
                trial(
                    root,
                    report,
                    f"{phase}-{i}-{mode}",
                    mode,
                    width,
                    sample,
                    seen,
                    flags,
                )
                builds += width
            products = {
                t["binary"]
                for mode, s in group.items()
                if not mode.startswith("stock")
                for t in s["targets"]
            }
            check(len(products) == 1, (phase, i, "changed native executable"))
            check(
                group == read(root / f"{phase}-group-{i}.json"),
                (phase, i, "changed group"),
            )
        summary = critical.summary(groups[1:])
        check(summary == report[phase + "-summary"] and summary["low_pressure"], phase)
        modes = summary["modes"]
        maximum = max(maximum, *(max(v["full_psi_us"]) for v in modes.values()))
        phases[phase] = {
            name: dict(
                wall_ms=d["wall_ms"],
                service_ms=d["worker_union_ms"],
                cpu_ratio=d["paired_cpu_ratio"],
                runtime_ratio=d["runtime_ratio"],
            )
            for name, d in modes.items()
            if name.startswith("gpu-dataflow")
        }
    check(report["low_pressure"] and maximum <= plan["psi_limit_us"], "pressure gate")
    return dict(
        builds=builds, requests=len(seen), max_full_psi_us=maximum, phases=phases
    )
