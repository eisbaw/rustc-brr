"""Reconcile each interleaved CUDA grid with Cargo, CUPTI and block timestamps."""

from collections import defaultdict
from itertools import combinations
import sqlite3
import struct

import trace_graph
import kernel_time

LEX = "rustc_lexer"
STAGES = trace_graph.KERNELS[LEX].split()
LANES = (
    128,
    1,
    1,
    1,
    1,
    1,
    64,
    256,
    32,
    64,
    256,
    128,
    128,
    256,
    256,
    1,
    64,
    1,
    1,
    32,
    1,
    128,
    256,
    128,
    32,
)


def check(ok, err):
    if not ok:
        raise ValueError(err)


def geometry(packet):
    magic, _, _, nodes, bodies = struct.unpack_from("<4s4I", packet)
    check(magic == b"QIN4" and bodies == 74 and nodes > 0, "invalid resolved lexer")
    # lexer-resolved/profile.cuh reserves 1536 adjustments after three slots per node and body.
    pcs = (1 + 3 * (nodes + bodies) + 1536 + 127) // 128
    return dict(
        zip(
            STAGES,
            zip(
                (
                    (nodes + 127) // 128,
                    1,
                    bodies,
                    bodies,
                    bodies,
                    bodies,
                    bodies,
                    bodies,
                    bodies,
                    bodies,
                    1,
                    pcs,
                    pcs,
                    bodies,
                    bodies,
                    1,
                    bodies,
                    bodies,
                    1,
                    1,
                    bodies,
                    bodies,
                    1,
                    bodies,
                    1,
                ),
                LANES,
                strict=True,
            ),
            strict=True,
        )
    )


def bind(g, root, sample, mode, *, geometry_for=geometry):
    groups = defaultdict(list)
    by_nonce = {}
    for row in sample["targets"]:
        event = row["physical"][LEX]
        folder = root / "attempts" / row["tag"]
        rec = g.load(folder / "rustc_lexer.json")
        job = dict(rec["worker"]["cohort"])
        key = int(event["nonce"])
        check(
            key == job["nonce"] == rec["library_nonce"]
            and key not in by_nonce
            and int(event["slot"]) == job["slot"]
            and int(event["status"]) == 0,
            job,
        )
        job.update(
            tag=row["tag"],
            issuer=int(event["tid"]),
            expected=geometry_for((folder / "input.qin").read_bytes()),
        )
        by_nonce[key] = job
        groups[job["leader"]].append(job)
    physical = {}
    for leader, jobs in groups.items():
        jobs.sort(key=lambda j: j["index"])
        width = len(jobs)
        check(
            leader in by_nonce
            and 1 <= width <= 4
            and {j["width"] for j in jobs} == {width}
            and len({j["slot"] for j in jobs}) == width
            and {j["tid"] for j in jobs} == {by_nonce[leader]["issuer"]}
            and [j["index"] for j in jobs] == list(range(width)),
            jobs,
        )
        physical[leader] = [j["nonce"] for j in jobs]
        check(leader in physical[leader] and (mode == "grouped" or width == 1), leader)
    sample.update(lexer_grids=physical, lexer_jobs=by_nonce)


def ranges(lines):
    rows = []
    for line in lines:
        if line.startswith("lexer_range "):
            fields = dict(f.split("=") for f in line.split()[1:])
            rows.append({k: v if k == "stage" else int(v) for k, v in fields.items()})
    return rows


def verify(sample, kernels, rows):
    jobs = sample["lexer_jobs"]
    spans = []
    index = {(v["nonce"], v["stage"]): v for v in rows}
    check(
        len(index) == len(rows) == len(jobs) * len(STAGES), "duplicate or missing range"
    )
    for kernel in kernels:
        if kernel["issuer"] not in jobs:
            continue
        name = kernel["name"]
        owners = kernel["owners"]
        total = max(jobs[n]["expected"][name][0] for n in owners)
        check(
            owners == sample["lexer_grids"][kernel["issuer"]]
            and kernel["grid_y"] == total
            and kernel["grid"] == len(owners),
            kernel,
        )
        # The template enum includes Resolve at index 1. Resolved inputs skip it.
        stage = STAGES.index(name)
        check(
            f"batch::stage<(batch::Stage){stage + int(stage > 0)}>" in kernel["symbol"],
            kernel,
        )
        blocks = []
        for i, n in enumerate(owners):
            v = index.pop((n, name))
            job = jobs[n]
            count, lanes = job["expected"][name]
            check(
                v["index"] == i
                and v["leader"] == kernel["issuer"]
                and v["slot"] == job["slot"]
                and v["width"] == len(owners)
                and v["count"] == count == v["seen"]
                and v["rows"] == total
                and v["lanes"] == lanes == kernel["block"]
                and 0 < v["first"] <= v["b0_first"] < v["b0_last"] <= v["last"],
                v,
            )
            blocks.append((v["b0_first"], v["b0_last"]))
        # A span covering all blocks of a job can contain gaps. Only
        # intersect the measured intervals of the first block of each job.
        for a, b in combinations(blocks, 2):
            lo, hi = max(a[0], b[0]), min(a[1], b[1])
            if hi > lo:
                spans.append((lo, hi))
    check(not index, "unclaimed range")
    return kernel_time.union_ns(spans)


def profile(g, sample, srv):
    raw = trace_graph.records(srv)
    metrics = trace_graph.measure(sample, raw)
    with sqlite3.connect(f"file:{srv.path}/device.sqlite?mode=ro", uri=True) as db:
        geom = {
            k: (y, name)
            for k, y, name in db.execute(
                "SELECT k.correlationId,k.gridY,s.value FROM CUPTI_ACTIVITY_KIND_KERNEL k JOIN StringIds s ON s.id=k.demangledName"
            )
        }
    for k in metrics["kernels"]:
        k["grid_y"], k["symbol"] = geom[k["correlation"]]
    metrics["units"] = kernel_time.by_unit(metrics["jobs"], metrics["kernels"])
    metrics["raw_launches"] = raw
    metrics["activity"] = kernel_time.activity(srv.path / "device.sqlite")
    if "lexer_grids" in sample:
        rows = ranges((srv.path / "stderr").read_text().splitlines())
        metrics["ranges"] = rows
        metrics["first_block_overlap_ns"] = verify(sample, metrics["kernels"], rows)
        broken = [dict(v) for v in rows]
        broken[0]["index"] += 1
        try:
            verify(sample, metrics["kernels"], broken)
        except ValueError:
            metrics["rejected_wrong_range"] = True
        else:
            raise RuntimeError("accepted corrupt block range")
    g.write(srv.path / "timeline.json", metrics)
    return {
        k: v
        for k, v in metrics.items()
        if k not in ("kernels", "jobs", "raw_launches", "activity", "ranges")
    }
