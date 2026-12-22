"""Reproduce the two native submissions in a restored Cargo checkout on GX10."""

import argparse
from collections import Counter
import os
from pathlib import Path
import runpy
from statistics import median
import sys

BASE = Path(__file__).resolve().parents[1]


def memory(root, report, p):
    def build(mode, tag):
        if mode in ("stock", "disabled"):
            return p.attempt(root, report, tag, mode), None
        spec = p.VARIANTS[mode]
        with p.session(root, report, tag, [spec]) as state:
            row = p.attempt(root, report, tag, spec, state, cold=True)
        return row, state[2][spec[1]].pid

    measure = runpy.run_path(str(BASE / "lexer-original-cargo/memory.py"))["measure"]
    modes = ["stock", "disabled", *(m for m in p.VARIANTS if not m.endswith("llvm"))]
    measure(root, report, modes, build)
    for mode, sample in report["memory"].items():
        sample["lexer_arena_bytes"] = sample.pop("worker_arena_bytes")
        if mode in p.VARIANTS:
            device = p.VARIANTS[mode][1]
            stats = report["sessions"][sample["tag"]]["servers"][device]
            sample["service_capacity_bytes"] = {
                key: int(stats.get(key, 0)) for key in ("host", "device", "pinned")
            }


def reconcile(root, report, p):
    # The session checks nonce order against the physical worker log. Reconcile
    # every session with the attempted builds, including all zero-work edits.
    physical = Counter()
    for session in report["sessions"].values():
        physical.update((r["folder"], "library") for r in session["driver"]["requests"])
        physical.update(
            (r["folder"], "program")
            for r in session["consumers"]
            if r["key"] in p.DEVICES
            and (root / "attempts" / r["folder"] / "program.json").exists()
        )
    expected, counts = Counter(), Counter()
    for folder in (root / "attempts").iterdir():
        row = p.read(folder / "sample.json")
        tag = folder.name
        counts["builds"] += 1
        p.require(tag == row["tag"], tag)
        if "-" not in row["mode"]:
            p.require(not row["dispatch"], tag)
            continue
        config = p.read(folder / "config.json")
        native = config.get("program") == "native"
        sent = row["dispatch"]
        lexer = "rustc_lexer" in sent
        consumer = native and "compiler" in sent and not row["exit"]
        p.require(
            lexer == ("receipt" in row) == (folder / "receipt.json").exists(), tag
        )
        p.require(consumer == ("physical" in row), tag)
        if lexer:
            expected[tag, "library"] += 1
        if consumer:
            expected[tag, "program"] += 1
            p.require(
                all(
                    row["program"][k] == row["import"][k]
                    for k in ("archive", "metadata")
                ),
                tag,
            )
            if lexer:
                p.require(row["receipt"]["published_ns"] <= sent["compiler"], tag)
        if "-noop-" in tag:
            p.require(not row["rebuilt"] and not sent, tag)
            counts["native_noops"] += 1
        if row["exit"]:
            p.require(not (folder / "program.json").exists(), tag)
            counts["native_refusals"] += 1
    p.require(
        counts["native_noops"]
        == len(report["edits"]) * len(p.DEVICES) * len(p.POLICIES)
        and expected == physical,
        (counts, expected - physical, physical - expected),
    )
    report["counts"] = dict(counts, **Counter(kind for _, kind in expected))


def check_products(report, p):
    """Bind all timed builds and warmups to the traced release link in the proof."""
    for policy, trace in report["traces"].items():
        ref = trace["row"]
        p.require(
            ref["binary"] == report["proof"][policy + "-native"]["release"], policy
        )
        for group in report["cold"] + report["steady"]:
            for device in p.DEVICES:
                row = group[f"{policy}-{device}-native"]
                for section, keys in (
                    (None, ("binary", "text")),
                    ("receipt", ("object", "packet", "archive", "metadata", "elf")),
                    ("physical", ("request", "object")),
                ):
                    actual = row[section] if section else row
                    expected = ref[section] if section else ref
                    for key in keys:
                        p.require(
                            actual[key] == expected[key], (row["tag"], section, key)
                        )


def budgets(report, p):
    # Only the three timed pairs enter these comparisons. Never derive a
    # paired speedup by dividing two medians.
    for phase in ("steady", "cold"):
        groups = report[phase][1:]
        p.require(len(groups) == 3, phase)
        for mode, stats in report[phase + "_medians"].items():
            rows = [group[mode] for group in groups]
            pairs = []
            for group, row in zip(groups, rows, strict=True):
                stock = group["stock"]["total_ns"]
                actual = row["total_ns"]
                if phase == "cold" and mode in p.VARIANTS:
                    p.require(
                        actual
                        == row["start_ns"] + row["elapsed_ns"] - row["launch_ns"],
                        mode,
                    )
                pairs.append(
                    dict(
                        stock_ms=stock / 1e6,
                        build_ms=actual / 1e6,
                        speedup=stock / actual,
                        gap_2x_ms=(actual - stock / 2) / 1e6,
                        gap_10x_ms=(actual - stock / 10) / 1e6,
                        runtime_ratio=row["runtime_median_ns"]
                        / group["stock"]["runtime_median_ns"],
                        binary_bytes=row["binary_bytes"],
                        text_bytes=row["text_bytes"],
                    )
                )
            stats.update(
                pairs=pairs,
                gap_10x_ms=median(v["gap_10x_ms"] for v in pairs),
                reached_2x=sum(v["speedup"] >= 2 for v in pairs),
                reached_10x=sum(v["speedup"] >= 10 for v in pairs),
            )
            if mode.endswith("-native"):
                policy, device, _ = p.VARIANTS[mode]
                stats["versus_stock_consumer"] = median(
                    g[f"{policy}-{device}-stock"]["total_ns"] / g[mode]["total_ns"]
                    for g in groups
                )
    for mode, profile in report["timing"].items():
        if mode.endswith("-native"):
            host_ms = (profile["before_send_us"] + profile["linker_us"]) / 1000
            profile["prep_plus_link_ms"] = host_ms
            profile["over_reference_ms"] = host_ms - 40.6
            profile["over_current_ms"] = (
                host_ms - report["steady_medians"]["stock"]["total_ms"] / 10
            )


def main(development):
    identity = None
    if not development:
        # Bind the original stage1 installation before any compiler driver import.
        sys.path.insert(0, str(BASE / "lexer-replay"))
        checkout = runpy.run_path(str(BASE / "lexer-replay/run.py"))["checkout"]
        identity = checkout()
    original = runpy.run_path(str(BASE / "original-program/run.py"))
    p = original["program"]
    root, report = p.setup(original_mir=True)
    report.update(checkout=identity, cpus=sorted(os.sched_getaffinity(0)))
    variants = [v for v in p.VARIANTS.values() if v[2] == "native"]
    edited = runpy.run_path(str(BASE / "compiler-replay/edits.py"))["edited"]
    with p.session(root, report, "incremental", variants) as state:
        edited(root, report, p, state)
    p.write(root / "edits.json", report)
    p.experiment(root, report)
    check_products(report, p)
    original["clients"](root, report)
    timing = runpy.run_path(str(BASE / "original-program/timing.py"))
    timing["profile_builds"](p, root, report)
    memory(root, report, p)
    reconcile(root, report, p)
    budgets(report, p)
    if not development:
        p.require(checkout() == identity, "checkout changed")
    p.write(root / "results.json", report)
    print(root / "results.json", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", action="store_true")
    main(parser.parse_args().development)
