"""Measure launch geometry, concurrency and host gaps on the same Cargo attempt."""

from collections import Counter
import json
from pathlib import Path


def host_intervals(root, row):
    """Partition an unprofiled build by host milestones, including service waits."""
    folder = root / "attempts" / row["tag"]
    units = {n: json.loads((folder / f"{n}.json").read_text()) for n in row["physical"]}
    xid, bias, lex, binary = "unicode_xid", "bench_input", "rustc_lexer", "compiler"
    requests = row["physical"]

    def stamp(unit, key):
        return int(requests[unit][key]) * 1000

    # BIAS may finish after lexer dispatch. Split on the required Unicode
    # producer and report the full service union separately.
    phases = [
        ("launch", row.get("charge_start_ns", row["start_ns"])),
        ("before_first_request", row["start_ns"]),
        ("through_unicode", min(stamp(n, "begin") for n in (xid, bias))),
        ("before_lexer", stamp(xid, "complete")),
        ("lexer_request", stamp(lex, "begin")),
        ("lexer_publication", stamp(lex, "complete")),
        ("consumer_dispatch", units[lex]["end_ns"]),
        ("before_consumer", units[binary]["begin_ns"]),
        ("consumer_request", stamp(binary, "begin")),
        ("after_consumer", stamp(binary, "complete")),
        ("exit", row["cargo_exit_ns"]),
    ]
    durations = {
        name: stop - start for (name, start), (_, stop) in zip(phases, phases[1:])
    }
    if (
        min(durations.values()) < 0
        or sum(durations.values()) != phases[-1][1] - phases[0][1]
    ):
        raise ValueError(f"unexpected graph overlap or missing phase for {row['tag']}")
    lib = units[lex]
    if "session_start_ns" in lib:
        # Client-side events, including the rendezvous in the middle.
        # Do not charge the entire session (including GPU time) to encoding.
        start, ready, resume, stop = (
            lib[key]
            for key in (
                "session_start_ns",
                "projected_ns",
                "resumed_ns",
                "session_end_ns",
            )
        )
        if not (
            start < ready <= lib["accepted_ns"] < lib["finished_ns"] <= resume < stop
            and stop - start == lib["encode"]["elapsed_ns"]
            and "project" not in lib
        ):
            raise ValueError(f"invalid fused session intervals for {row['tag']}")
        lexer = dict(
            lexer_projection_ns=ready - start,
            lexer_encode_ns=stop - resume,
            lexer_exchange_ns=resume - ready,
        )
    else:
        lexer = dict(
            lexer_projection_ns=lib["project"]["elapsed_ns"],
            lexer_encode_ns=lib["encode"]["elapsed_ns"],
        )
    return dict(
        phases_ns=durations, worker_union_ns=row["service_union_us"] * 1000, **lexer
    )


def timeline(root, trace):
    row = trace["sample"]
    data = json.loads((root / row["tag"] / "timeline.json").read_text())
    kernels = data["kernels"]
    # Live sqlite rows are tuples. Archived JSON records are lists.
    if [k[0] for k in kernels] != trace["kernels"] or data["copies"] != [
        list(copy) for copy in trace["copies"]
    ]:
        raise ValueError("timeline from a different attempt")

    def union(events, indices):
        total = end = 0
        for start, stop in sorted((e[indices[0]], e[indices[1]]) for e in events):
            if stop < start:
                raise ValueError("negative interval")
            total += max(0, stop - max(start, end))
            end = max(end, stop)
        return total

    active = union(kernels, (3, 4))
    if active / 1000 != trace["union_us"] or active > row["total_ns"]:
        raise ValueError("invalid trace duration")
    # These grids are 1D. A thread count is not an occupancy measurement.
    elapsed = Counter()
    gaps = []
    last = None
    end = 0
    for name, grid, block, start, stop, *_ in kernels:
        elapsed[name, grid, block] += stop - start
        if end and start > end:
            gaps.append(dict(before=last, after=name, ns=start - end))
        if stop > end:
            end = stop
            last = name
    # Worker stamps are host monotonic times. Never subtract CUPTI timestamps
    # from them. Service intervals also include queuing on driver calls.
    services = sorted(
        (int(v["begin"]), int(v["complete"]), name)
        for name, v in row["physical"].items()
    )
    if union(services, (0, 1)) != row["service_union_us"]:
        raise ValueError("service interval mismatch")
    wait = []
    prior = row["start_ns"]
    for begin, complete, name in services:
        if not row["start_ns"] <= begin * 1000 <= complete * 1000 <= row["end_ns"]:
            raise ValueError("worker outside build")
        if begin * 1000 > prior:
            wait.append(dict(until=name, ns=begin * 1000 - prior))
        prior = max(prior, complete * 1000)
    wait.append(dict(until="close", ns=row["end_ns"] - prior))
    if sum(g["ns"] for g in wait) + row["service_union_us"] * 1000 != row["total_ns"]:
        raise ValueError("incomplete host attribution")
    return dict(
        wall_ns=row["total_ns"],
        kernel_union_ns=active,
        kernel_fraction=active / row["total_ns"],
        # Includes runtime DSOs loaded by the service outside the build.
        service_explicit_copy_union_ns=union(data["copies"], (2, 3)),
        aggregate_kernel_ns=sum(elapsed.values()),
        single_warp_or_smaller_ns=sum(
            v for (_, g, b), v in elapsed.items() if g * b <= 32
        ),
        kernels=[
            dict(name=n, grid=g, block=b, ns=v)
            for (n, g, b), v in elapsed.most_common()
        ],
        largest_kernel_gaps=sorted(gaps, key=lambda k: k["ns"], reverse=True)[:6],
        outside_worker=wait,
    )


def run(graph, root, report):
    archive, resident = [graph.profile(root, report, pie) for pie in (1, 2)]
    reference = resident["sample"]
    graph.parity([reference, archive["sample"]])
    saved = archive["consumer_h2d"] - resident["consumer_h2d"]
    graph.require(saved == archive["sample"]["reuploaded_bytes"] > 0, saved)
    for trial in archive, resident:
        trial["timing"] = timeline(root, trial)
        print(
            trial["sample"]["tag"],
            "kernel fraction",
            trial["timing"]["kernel_fraction"],
            "top kernels",
            trial["timing"]["kernels"][:4],
            flush=True,
        )
    return dict(
        traces=[archive, resident],
        saved_h2d=saved,
        loader=graph.providers(root, report, reference),
        controls=graph.controls(root, report, reference),
    )


if __name__ == "__main__":
    import sys

    root = Path(sys.argv[1])
    record = json.loads((root / "results.json").read_text())
    from statistics import median

    for mode in ("cpu-pie2", "gpu-pie2", "cpu-pie2-cache", "gpu-pie2-cache"):
        if mode.endswith("-cache") and record.get("discovery_failures"):
            continue
        measured = [
            host_intervals(root, x[mode]) for x in record["steady"][1:] if mode in x
        ]
        if measured and len(measured) == len(record["steady"]) - 1:
            print(
                mode,
                "median ms",
                {
                    k: round(median(x["phases_ns"][k] for x in measured) / 1e6, 3)
                    for k in measured[0]["phases_ns"]
                },
            )
    for trial in record.get("profile", record)["traces"]:
        print(json.dumps(timeline(root, trial)))
