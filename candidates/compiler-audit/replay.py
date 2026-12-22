"""Recompute the paired Cargo screen from per-attempt logs and worker events."""

from collections import Counter
import json
from hashlib import sha256
from pathlib import Path
from statistics import median
import sys

UNITS = {"bench_input", "rustc_lexer", "unicode_xid", "compiler"}
NATIVE = [p + "-" + d for p in ("typed", "resolved") for d in ("cpu", "gpu")]
MODES = {"stock", "disabled", *NATIVE}


def check(condition, *reason):
    if not condition:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def samples(report):
    full = {
        "stock",
        "disabled",
        *(
            m + "-" + b
            for m in NATIVE
            for b in ("stock", "native", "llvm")
            if b != "llvm" or m.endswith("gpu")
        ),
    }
    for phase in ("steady", "cold"):
        check(len(report[phase]) == 4, phase)
        for i, group in enumerate(report[phase]):
            check(set(group) == full, phase)
            for mode, row in group.items():
                tag = f"{phase}-{i}-{mode}"
                yield tag, row, UNITS, tag if phase == "cold" else "persistent"
    check(len(report["edits"]) == 3, "edit count")
    for i, trial in enumerate(report["edits"]):
        for step in (
            "prime",
            "consumer",
            "restore",
            "library",
            "revert",
            "breaking",
            "repair",
            "noop",
        ):
            changed = {
                "prime": UNITS,
                "consumer": {"compiler"},
                "restore": {"compiler"},
                "breaking": {"rustc_lexer"},
                "noop": set(),
            }.get(step, {"rustc_lexer", "compiler"})
            check(set(trial[step]) == MODES, step)
            ref = trial["references"].get(step)
            if step in ("consumer", "library", "breaking", "repair"):
                yield (
                    f"edit-{i}-{step}-stock-fresh",
                    ref,
                    UNITS - ({"compiler"} if step == "breaking" else set()),
                    "incremental",
                )
            for mode, row in trial[step].items():
                if ref:
                    check(
                        row["sources"] == ref["sources"]
                        and row.get("output") == ref.get("output")
                        and row["exit"] == ref["exit"],
                        step,
                        mode,
                    )
                if step == "noop":
                    check(
                        all(
                            row[k] == trial["repair"][mode][k]
                            for k in ("binary", "archive", "metadata", "output")
                        ),
                        mode,
                    )
                if step == "consumer":
                    check(
                        row["archive"] == trial["prime"][mode]["archive"]
                        and row["binary"] != trial["prime"][mode]["binary"],
                        mode,
                    )
                if step == "breaking" and mode in NATIVE:
                    prior = trial["revert"][mode]
                    check(
                        prior["text"] == row["text"]
                        and prior["metadata"] != row["metadata"],
                        mode,
                    )
                yield f"edit-{i}-{step}-{mode}", row, changed, "incremental"
    for m in NATIVE:
        pair = report["stale"][m]
        check(
            pair["rejected"]["archive"]
            == trial["library"][m]["archive"]
            != pair["recovery"]["archive"]
            == trial["repair"][m]["archive"],
            m,
        )
        yield "edit-2-stale-" + m, pair["rejected"], set(), "incremental"
        yield "edit-2-recover-" + m, pair["recovery"], {"compiler"}, "incremental"
    for p in ("resolved", "typed"):
        yield f"trace-{p}-gpu", report["traces"][p]["row"], UNITS, "trace-" + p


def timing(report):
    result = {}
    for phase in ("cold", "steady", "consumer", "library", "noop"):
        fresh = phase in ("cold", "steady")
        groups = report[phase][1:] if fresh else [g[phase] for g in report["edits"]]
        summary = report[phase + "_medians"] if fresh else report["edit_medians"][phase]
        result[phase] = {}
        for m, v in summary.items():
            rows = [g[m] for g in groups]

            def median_ratio(baseline):
                return median(
                    q[baseline]["total_ns"] / q[m]["total_ns"] for q in groups
                )

            check(
                abs(v["total_ms"] - median(x["total_ns"] for x in rows) / 1e6) < 1e-8
                and v["speedup"] == median_ratio("stock"),
                m,
            )
            if "-gpu" in m and (m.endswith("native") or not fresh):
                check(v["cpu_ratio"] == median_ratio(m.replace("-gpu", "-cpu")), m)
            if phase != "noop":
                check(
                    all(
                        len(x["runtime_ns"]) == 6
                        and median(x["runtime_ns"][1:]) == x["runtime_median_ns"]
                        for x in rows
                    ),
                    m,
                )
                check(
                    v["runtime_ratio"]
                    == median(
                        q[m]["runtime_median_ns"] / q["stock"]["runtime_median_ns"]
                        for q in groups
                    ),
                    m,
                )
            if (
                phase in ("steady", "consumer", "library")
                and "-gpu" in m
                and (m.endswith("native") or not fresh)
            ):

                def remaining(r):
                    physical = r["physical"]
                    service = r.get("worker_ns", 0) + 1000 * (
                        physical["complete"] - physical["sent"]
                    )
                    return r["total_ns"] - service

                result[phase][m] = dict(
                    paired_zero_worker=median(
                        g["stock"]["total_ns"] / remaining(g[m]) for g in groups
                    ),
                    gap_ms=median(
                        remaining(g[m]) - g["stock"]["total_ns"] / 2 for g in groups
                    )
                    / 1e6,
                )
    return result


def audit(root):
    report = read(root / "results.json")
    identity = read(root / "identity.json")
    checkout = report["checkout"]
    check(
        checkout["pristine"]
        and checkout["parent"] == identity["parent_revision"]
        and checkout["fork"] == identity["fork"]["revision"],
        "checkout",
    )
    physical = {}
    for log in root.glob("*/*/service.log"):
        for line in log.read_text().splitlines():
            if not line.startswith(("library ", "request ")):
                continue
            kind, *fields = line.split()
            info = dict(x.split("=", 1) for x in fields)
            nonce = int(info["nonce"])
            check(nonce not in physical, nonce)
            physical[nonce] = (kind, log.parent.name, log.parent.parent.name, info)
    counts = Counter()
    tags = set()
    for tag, r, expected, session in samples(report):
        folder = root / "attempts" / tag
        check(
            tag not in tags and r["tag"] == tag and read(folder / "sample.json") == r,
            tag,
        )
        tags.add(tag)
        events = [
            json.loads(line) for line in (folder / "cargo.out").read_text().splitlines()
        ]
        changed = [
            e["target"]["name"].replace("-", "_")
            for e in events
            if e["reason"] == "compiler-artifact" and not e["fresh"]
        ]
        check(
            changed == r["rebuilt"]
            and set(changed) == expected
            and len(changed) == len(expected),
            tag,
        )
        check(
            {f.stem: read(f)["begin_ns"] for f in folder.glob("*.dispatch")}
            == r["dispatch"],
            tag,
        )
        native = r["mode"] in NATIVE
        failure = (
            "E0603"
            if "-breaking-" in tag
            else "stale dependency"
            if "-stale-" in tag
            else None
        )
        check(bool(r["exit"]) == bool(failure), tag)
        if failure:
            check(
                failure.encode()
                in (folder / "cargo.err").read_bytes()
                + (folder / "cargo.out").read_bytes(),
                tag,
            )
        check(
            set(r["dispatch"])
            == ((expected | ({"compiler"} if failure else set())) if native else set()),
            tag,
        )
        check(("receipt" in r) == (native and "rustc_lexer" in expected), tag)
        check(
            ("physical" in r)
            == (
                native
                and "compiler" in expected
                and read(folder / "config.json")["program"] == "native"
            ),
            tag,
        )
        startup = (
            report["sessions"][session]["startup_ns"]
            if tag.startswith("cold-") and native
            else 0
        )
        check(
            0 < r["cargo_ns"] <= r["elapsed_ns"]
            and r["total_ns"] == r["elapsed_ns"] + startup,
            tag,
        )
        if "receipt" in r:
            receipt = read(folder / "receipt.json")
            check(
                r["receipt"] == receipt
                and receipt["packet"] == digest(folder / "input.qin")
                and receipt["object"] == digest(folder / "native.o")
                and digest(folder / "code.bin") == r["text"],
                tag,
            )
            kind, device, service, info = physical.pop(receipt["library_nonce"])
            check(
                kind == "library"
                and service == session
                and device == r["mode"].split("-")[-1]
                and info == r["library"]
                and info["tag"] == tag,
                tag,
            )
            counts[device + "-" + kind] += 1
        if "physical" in r:
            p = r["physical"]
            kind, device, service, info = physical.pop(p["nonce"])
            check(
                kind == "request"
                and service == session
                and device == r["mode"].split("-")[-1]
                and all(str(p[k]) == v for k, v in info.items()),
                tag,
            )
            check(
                read(folder / "program.json") == r["program"]
                and r["program"]["archive"]
                == r.get("archive", r.get("receipt", {}).get("archive")),
                tag,
            )
            counts[device + "-" + kind] += 1
    check(
        not physical
        and tags == {x.name for x in (root / "attempts").iterdir()}
        and len(tags) == 262,
        "unaccounted work",
    )
    return dict(
        attempts=len(tags),
        requests=counts,
        projection=timing(report),
        input=digest(root / "results.json"),
    )


if __name__ == "__main__":
    print(json.dumps(audit(Path(sys.argv[1])), indent=2))
