"""Decode the lexer block witnesses. Times use the device global timer domain."""

from collections import Counter
import struct
from lexer_image import check

BLOCK = struct.Struct("<QQIIQIIQII8I")
# Other masks describe participating code paths and are kept out of the
# useful-work test. Even a useful vote can include a lot of idle time.
USEFUL = {
    "inferOwners": "produced a type or receiver solution",
    "publishAdjustments": "wrote an adjustment start index (possibly an empty sequence)",
    "runtimeLocals": "visited a reachable instruction for local declaration",
    "lowerBodies": "lowerLane returned used",
    "mirrorSites": "mirrored a source site",
    "select": "lowered a live program counter",
    "verifyFixups": "verified a live program counter",
    "runtimeBlocks": "assigned a reachable instruction in a live instance",
    "runtimeEncode": "assigned a reachable instruction in a live instance",
}
OWNER = ("inferOwners", "publishAdjustments", "runtimeLocals")


def decode(data, job, ranges, stages, work, stats):
    n = job["nonce"]
    check(
        job["leader"] == n
        and job["width"] == 1
        and job["index"] == 0
        and set(job["expected"]) == set(stages),
        n,
    )
    expected = sum(job["expected"][k][0] for k in stages)
    check(len(data) == BLOCK.size * expected, ("block length", n))
    records = BLOCK.iter_unpack(data)
    last = 0
    for i, stage in enumerate(stages):
        rows, width = job["expected"][stage]
        check(width in (1, 32, 64, 128, 256), width)
        r = ranges[n, stage]
        check(
            r["first"] >= last and r["count"] == rows and r["lanes"] == width,
            (stage, n, "stream order"),
        )
        last = r["last"]
        stat = stats[stage]
        firsts, ends = [], []
        for b in range(rows):
            (
                start,
                end,
                lanes,
                ordinal,
                nonce,
                parallel,
                serial,
                ordered,
                k,
                x,
                *masks,
            ) = next(records)
            ident = (stage, n, b)
            check(
                (nonce, k, x, ordinal) == (n, i + int(i > 0), 0, b),
                ("block identity", ident),
            )
            check(
                0 < start < end and 0 <= ordered <= end - start, ("block clock", ident)
            )
            firsts.append(start)
            ends.append(end)
            bits = sum(m << (32 * j) for j, m in enumerate(masks))
            check(
                bits.bit_length() <= width and bits.bit_count() == lanes,
                ("ballot", ident),
            )
            counts = stat["counts"]
            counts.update(
                blocks=1,
                lanes=lanes,
                capacity=width,
                warps=(width + 31) // 32,
                participating_warps=sum(bool(m) for m in masks),
                block_ns=end - start,
                ordered_ns=ordered,
                parallel=parallel,
                serial=serial,
            )
            if stage in OWNER:
                check(
                    work.pop(ident) == (lanes, parallel, serial, ordered, end - start),
                    ("owner", ident),
                )
            else:
                check(not (parallel or serial or ordered), ident)
            if end - start > stat["longest"].get("block_ns", 0):
                stat["longest"] = dict(
                    block_ns=end - start,
                    ordered_ns=ordered,
                    nonce=n,
                    tag=job["tag"],
                    slot=job["slot"],
                    row=b,
                    lanes=lanes,
                )
        check(
            (min(firsts), max(ends), firsts[0], ends[0])
            == tuple(r[k] for k in ("first", "last", "b0_first", "b0_last")),
            ("range", n, stage),
        )


def analyze(root, trial, timeline, stages):
    sample = trial["sample"]
    ranges = {(r["nonce"], r["stage"]): r for r in timeline["ranges"]}
    stats = {
        k: dict(
            counts=Counter(),
            longest={},
            vote=USEFUL.get(k, "participation or extent only"),
        )
        for k in stages
    }
    work = {}
    for line in (root / sample["label"] / "stderr").read_text().splitlines():
        if line.startswith("lexer_work "):
            v = dict(x.split("=", 1) for x in line.split()[1:])
            ident = (v["stage"], int(v["nonce"]), int(v["owner"]))
            check(ident not in work, ident)
            work[ident] = tuple(
                int(v[k])
                for k in ("lanes", "parallel", "serial", "serial_ns", "elapsed_ns")
            )
    for n, job in sample["lexer_jobs"].items():
        data = (root / "attempts" / f"lanes-{n}.bin").read_bytes()
        decode(data, job, ranges, stages, work, stats)
    check(
        not work
        and sum(s["counts"]["blocks"] for s in stats.values()) * BLOCK.size
        == trial["witness_bytes"],
        "unclaimed rows",
    )
    for stage, s in stats.items():
        c = s["counts"]
        if stage in OWNER:
            w = trial["work"][stage]
            check(
                [
                    c[k]
                    for k in ("serial", "parallel", "ordered_ns", "block_ns", "blocks")
                ]
                == [
                    w[k]
                    for k in (
                        "serial",
                        "parallel",
                        "ordered_block_ns",
                        "total_block_ns",
                        "owners",
                    )
                ],
                stage,
            )
        s["fraction"] = c["lanes"] / c["capacity"]
    return stats
