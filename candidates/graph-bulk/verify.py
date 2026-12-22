"""Rebind raw CUDA launches to per-thread Cargo requests in retained traces."""

import hashlib
import json
import runpy
import subprocess
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import admission
from audit import check_groups, trial

BASE = Path(__file__).resolve().parents[2]
# E-4c7817c5, D-966ba2d6. Require the exact retained data before extraction.
DIGEST = "5eabe1b54cbd5c992a4f0ced34d3f3be7d89bb9180fda3b094b4840ceaa82e30"
flow = runpy.run_path(str(BASE / "candidates/lexer-dataflow/run.py"))
grids = flow["grids"]
trace_graph = grids.trace_graph
kernel_time = flow["kernel_time"]


def check(ok, error):
    if not ok:
        raise ValueError(error)


def read(p):
    return json.loads(p.read_bytes())


def canonical(x):
    return json.loads(json.dumps(x))


def verify_trace(root, report, label, trial, *, block_bytes=None):
    result = device_trace(root, report, label, trial, block_bytes=block_bytes)
    check(result.pop("clock_inversions_ns") == [], (label, "host/device chronology"))
    return result


def device_trace(root, report, label, trial, *, block_bytes=None):
    """Reconstruct device intervals by correlation ID and stream order.

    CPU launch timestamps and GPU execution times are independent here.
    Consumers requiring a common time base must use verify_trace.
    """
    folder = root / ("trace-" + label)
    timeline = read(folder / "timeline.json")
    sample = trial["sample"].copy()
    mode = sample["mode"]
    pin = report["tools"]["variants"][mode]
    (pid,) = set(t["worker_pid"] for t in sample["targets"])
    check(
        label == f"{sample['width']}-{mode}" and mode in ("gpu-dataflow", "gpu-slots"),
        label,
    )
    check(
        (folder / "service.log").read_text().splitlines()[0]
        == f"listening pid={pid} version={pin['version']}",
        label,
    )
    service = report["services"][folder.name]
    check(
        service["variant"] == mode
        and service["stats"]["pid"] == pid
        and pin["worker"] in service["command"],
        label,
    )
    verify_slots(folder, sample)
    raw = timeline["raw_launches"]
    check(
        len(raw) == 56 * sample["width"] == len({r[-1] for r in raw})
        and len({r[2] for r in raw}) == 1
        and all(
            (r[0] >> 24) & 0xFFFFFF == pid and r[1] > 0 and 0 < r[4] < r[5] for r in raw
        ),
        label,
    )
    inversions = [r[1] - r[4] for r in raw if r[1] > r[4]]
    if block_bytes is not None:
        # The activity probe has one issuing thread per stream. Independent
        # clocks must each preserve the sequence on that stream.
        previous = {}
        for r in raw:
            if r[3] in previous:
                prev = previous[r[3]]
                check(
                    prev[0] == r[0]
                    and prev[1] < r[1]
                    and prev[5] <= r[4]
                    and prev[-1] < r[-1],
                    (label, "stream order"),
                )
            previous[r[3]] = r
    geometry = flow["Dataflow"].geometry if mode == "gpu-dataflow" else grids.geometry
    grids.bind(SimpleNamespace(load=read), root, sample, mode, geometry_for=geometry)
    for k in ("lexer_jobs", "lexer_grids"):
        check(canonical(sample[k]) == trial["sample"][k], k)
    replay = trace_graph.measure(sample, raw)
    replay["units"] = kernel_time.by_unit(replay["jobs"], replay["kernels"])
    for k, v in replay.items():
        if k != "kernels":
            check(canonical(v) == timeline[k], k)
    check(
        set(trial["metrics"])
        == (set(replay) - {"jobs", "kernels"})
        | {"first_block_overlap_ns", "rejected_wrong_range"},
        "missing trace metrics",
    )
    for k, v in trial["metrics"].items():
        check(v == timeline[k], k)
    kernels = timeline["kernels"]
    for actual, stored in zip(replay["kernels"], kernels, strict=True):
        check(
            actual
            == {k: v for k, v in stored.items() if k not in ("symbol", "grid_y")},
            actual,
        )
    rows = grids.ranges((folder / "stderr").read_text().splitlines())
    check(
        rows == timeline["ranges"]
        and grids.verify(sample, kernels, rows) == timeline["first_block_overlap_ns"],
        label,
    )
    streams = replay["units"]["rustc_lexer"]["threads"]
    check(
        all(len(ids) == 1 for ids in streams.values())
        and len({v[0] for v in streams.values()}) == len(streams),
        label,
    )
    activity = timeline["activity"]
    copies = activity["copies"]
    check(
        kernel_time.union_ns((a, b) for a, b, _, _ in copies) == activity["copy_ns"],
        label,
    )
    sizes = Counter()
    for a, b, n, kind in copies:
        sizes[kind] += n
    if block_bytes is None:
        block_bytes = 48 if mode == "gpu-dataflow" else 32
    witness = sum(
        block_bytes * k["grid_y"] * k["grid"]
        for k in kernels
        if k["issuer"] in sample["lexer_jobs"]
    )
    check(witness == trial["witness_bytes"], label)
    sizes[2] -= witness
    x = trial["transfers"]
    check(
        sizes == Counter({1: x["h2d_bytes"], 2: x["d2h_bytes"], 8: x["d2d_bytes"]}),
        label,
    )
    # Mapped host writes are absent from the CUDA memcpy timeline.
    mapped = [
        dict(field.split("=", 1) for field in line.split()[2:])
        for line in (folder / "stderr").read_text().splitlines()
        if line.startswith("GPU whole ")
    ]
    outputs = Counter(
        t["physical"][unit]["elf"]
        for t in sample["targets"]
        for unit in ("unicode_xid", "compiler")
    )
    check(Counter(int(v["elf"]) for v in mapped) == outputs, "unmatched ELF readback")
    mapped_bytes = sum(int(v["readback"]) for v in mapped) + sum(
        8 + t["physical"]["bench_input"]["metadata"] for t in sample["targets"]
    )
    check(mapped_bytes == x["mapped_readback_bytes"], "mapped bytes")
    unit = replay["units"][grids.LEX]
    return dict(
        clock_inversions_ns=inversions,
        launches=len(raw),
        kernel_ns=replay["kernel_union_ns"],
        copy_ns=activity["copy_ns"],
        lexer_ns=unit["union_ns"],
        lexer_overlap_ns=unit["cross_target_overlap_ns"],
        peak_lexer=unit["peak_kernels"],
    )


def verify_slots(folder, sample):
    """Match the worker's own request log before attributing a single kernel."""
    events = {}
    slots = defaultdict(list)
    for line in (folder / "service.log").read_text().splitlines():
        if line.startswith(("request ", "library ")):
            event = dict(x.split("=", 1) for x in line.split()[1:])
            nonce = event["nonce"]
            check(nonce not in events, "duplicate logged nonce")
            events[nonce] = event
            slots[event["slot"]].append(event)
    for t in sample["targets"]:
        for row in t["physical"].values():
            nonce = str(row["nonce"])
            check(nonce in events, "duplicate or unknown request")
            event = events.pop(nonce)
            check(all(str(row[k]) == v for k, v in event.items()), nonce)
    check(not events, "unclaimed worker requests")
    for jobs in slots.values():
        last = 0
        check(len({j["tid"] for j in jobs}) == 1, "slot moved between threads")
        for job in sorted(jobs, key=lambda j: int(j["begin"])):
            check(
                last <= int(job["begin"]) <= int(job["complete"]),
                "overlapping use of a slot",
            )
            last = int(job["complete"])


def queries(root, r):
    # Only the excluded primes have query logging enabled.
    count = 0
    for width in (1, 8):
        for mode in (
            "cpu-indexed",
            "gpu-slots",
            "gpu-dataflow",
            "cpu-indexed-cache",
            "gpu-dataflow-cache",
        ):
            label = f"prime-warm-{width}-0-{mode}"
            sample = read(root / (label + "-evidence.json"))
            check(
                sample["audit"]
                and sample["label"] == label
                and len(sample["targets"]) == width,
                label,
            )
            for t in sample["targets"]:
                keys, summary = flow["cohort"].session.queries.read(
                    root / "attempts" / t["tag"], True
                )
                check(
                    sorted([q, k, n] for (q, k), n in keys.items())
                    == r["provider_keys"]
                    and summary["hits_by_name"] == r["hit_counts"]
                    and summary == t["query_audit"],
                    t["tag"],
                )
                count += 1
    return count


def controls(root, r):
    def rejected(row, reason):
        log = (root / "attempts" / row["tag"] / "cargo.err").read_text()
        check(
            row["code"] == 101 and reason in row["rejected"] and row["rejected"] in log,
            row["tag"],
        )

    iso = r["isolation"]
    for name in ("control-good-a", "control-good-b", "producer-peer", "cancel-peer"):
        check(iso[name]["code"] == 0, name)
    for name in ("control-cross-a", "control-cross-b"):
        rejected(iso[name], "crossed producer receipt")
    rejected(iso["stale-source"], "stale source")
    rejected(iso["stale-metadata"], "stale metadata")
    rejected(iso["producer-error"], "native bench_input failed")
    rejected(iso["cancelled"], "SIGKILL")
    check(
        iso["cancel"]["phase"] == "before publication" and iso["repair"]["binary"],
        "cancel",
    )
    for pub, unit in [
        (iso["publication"], "bench_input"),
        (r["lexer_publication"], grids.LEX),
    ]:
        check(
            pub["interruption"]["code"] == 101
            and pub["interruption"]["previous_binary"] == pub["prime"]["binary"]
            and not pub["retry"]["rejected"]
            and pub["retry"]["dirty"] == sorted([unit, "compiler"]),
            unit,
        )
    for name, reason in dict(
        early="premature local query",
        duplicate="duplicate projection",
        corrupt="damaged device export",
        metadata="stale metadata",
        syntax="native encode failed",
    ).items():
        rejected(r["rejected"][name], reason)
    for name, deps in dict(
        leaf=[],
        public=["bench_input"],
        rustc_lexer=[grids.LEX],
        unicode_xid=["unicode_xid", grids.LEX],
    ).items():
        row = r["edits"][name]
        check(
            row["noop"]["dirty"] == []
            and row["edited"]["dirty"] == sorted(["compiler", *deps])
            and row["edited"]["binary"] != row["prime"]["binary"],
            name,
        )
    check(
        r["loader"]["panic"]["exit"] == 101 and len(set(r["generic"].values())) == 1,
        "stock import or panic",
    )
    check(
        r["coverage"]["measured"] == ["compiler"]
        and not r["coverage"]["eligible_for_suite_claim"]
        and set(r["coverage"]["unsupported"])
        == {"tiny", "generic", "derive-json", "args-cli"},
        "coverage",
    )


def negative_controls(root, r):
    from copy import deepcopy

    key = "8-gpu-dataflow"
    for fault in ("swap", "duplicate"):
        row = deepcopy(r["traces"][key])
        if fault == "swap":
            row["sample"]["targets"] = r["traces"]["8-gpu-slots"]["sample"]["targets"]
        else:
            a, b = row["sample"]["targets"][:2]
            b["physical"][grids.LEX]["nonce"] = a["physical"][grids.LEX]["nonce"]
        try:
            verify_trace(root, r, key, row)
        except ValueError:
            continue
        raise ValueError(f"accepted {fault} with unchanged launch count")
    group = r["warm-8"][1]
    for fault in ("swap", "duplicate"):
        sample = deepcopy(group["gpu-dataflow"])
        targets = sample["targets"]
        if fault == "swap":
            # Keep the original payload, mode, request clocks and launch count.
            for dest, src in zip(targets, group["gpu-slots"]["targets"], strict=True):
                dest["worker_pid"] = src["worker_pid"]
        else:
            targets[1]["physical"][grids.LEX]["nonce"] = targets[0]["physical"][
                grids.LEX
            ]["nonce"]
        try:
            trial(root, r, sample["label"], "gpu-dataflow", 8, sample, set(), {})
        except ValueError:
            continue
        raise ValueError(f"accepted {fault} in timed build")


def audit(root):
    r = read(root / "results.json")
    check(
        r["prior"] == admission.verify()
        and r["checkout"]["pristine"]
        and r["checkout"]["parent"] == "c7b844e03c5c06749c4864e0dc4c595a8dcb7726",
        "admission",
    )
    controls(root, r)
    trace = {
        label: verify_trace(root, r, label, r["traces"][label])
        for label in ("1-gpu-slots", "1-gpu-dataflow", "8-gpu-slots", "8-gpu-dataflow")
    }
    measurements = check_groups(root, r)
    negative_controls(root, r)
    return dict(
        measurements=measurements,
        query_sessions=queries(root, r),
        traces=trace,
        rejected_controls=[
            "trace swap",
            "trace duplicate",
            "timed swap",
            "timed duplicate",
        ],
    )


if __name__ == "__main__":
    asset = BASE / "hyp/assets" / DIGEST
    with asset.open("rb") as f, TemporaryDirectory() as output:
        check(
            hashlib.file_digest(f, "sha256").hexdigest() == DIGEST, "changed E-4c7817c5"
        )
        f.seek(0)
        subprocess.run(["tar", "--zstd", "-xf", "-", "-C", output], stdin=f, check=True)
        print(json.dumps(audit(Path(output)), indent=2))
