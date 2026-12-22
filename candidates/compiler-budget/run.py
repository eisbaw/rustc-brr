"""Partition existing complete Cargo attempts, accounting for overlapping requests once."""

from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import tarfile

ASSETS = Path(__file__).resolve().parents[2] / "hyp/assets"
SOURCES = {
    "compiler": "ba888a7ff42c35b8d81f28c379d2438b34098ff90f566c348d752fb643d31445",
    "eight": "c59f562dc9f534bf9b59d0e27e15af2d823f8cd2956fa4527c52a47025d7fbbd",
}


def union(intervals):
    total = stop = 0
    for start, end in sorted(intervals):
        if not 0 < start <= end:
            raise ValueError((start, end))
        total += max(0, end - max(start, stop))
        stop = max(stop, end)
    return total


def account(group, name, count, cold):
    r = group[name]
    cpu = group[name.replace("gpu", "cpu")]
    stock = group["stock"]
    lib = r["receipt"]
    start = r["start_ns"]
    end = r["end_ns"] if count == 8 else start + r["elapsed_ns"]
    startup = r["total_ns"] - (end - start)
    if any(v["exit"] or len(set(v["rebuilt"])) != count + 3 for v in (stock, cpu, r)):
        raise ValueError("unmatched build")
    if startup < 0 or bool(startup) != cold:
        raise ValueError("startup charge")
    clients = (
        list(r["programs"].values())
        if count == 8
        else [dict(r["program"], physical=r["physical"])]
    )
    if len(clients) != count or len({p["physical"]["nonce"] for p in clients}) != count:
        raise ValueError("request count")
    intervals = []
    for p in clients:
        h = p["physical"]
        a, b = h["sent"] * 1000, h["finish"] * 1000
        if not (
            h["ok"]
            and lib["published_ns"] <= p["begin_ns"] <= p["start_ns"]
            and p["start_ns"] // 1000 <= h["sent"] <= h["complete"] <= h["finish"]
            and h["complete"] <= p["end_ns"] // 1000 <= end // 1000
        ):
            raise ValueError("client timestamps")
        intervals.append((a, b))
    first = min(a for a, b in intervals)
    last = max(b for a, b in intervals)
    active = union(intervals)
    # Sequential wall segments. The tail includes final linking and Cargo exit.
    marks = [
        start,
        lib["begin_ns"],
        lib["accepted_ns"],
        lib["finished_ns"],
        lib["published_ns"],
        first,
        last,
        end,
    ]
    if marks != sorted(marks):
        raise ValueError(marks)
    segments = dict(
        zip(
            (
                "prefix",
                "projection",
                "library_request",
                "publication",
                "to_first_send",
                "consumer_span",
                "tail",
            ),
            [b - a for a, b in zip(marks, marks[1:])],
            strict=True,
        )
    )
    total = r["total_ns"]
    removed = segments["library_request"] + active
    stock_ns = stock["total_ns"]
    rest = total - removed
    return dict(
        tag=r["tag"],
        ms={
            k: v / 1e6
            for k, v in dict(
                **segments,
                startup=startup,
                consumer_union=active,
                stock=stock_ns,
                cpu=cpu["total_ns"],
                total=total,
                budget=stock_ns / 10,
                zero_service=rest,
                excess=rest - stock_ns / 10,
            ).items()
        },
        stock_over_gpu=stock_ns / total,
        cpu_over_gpu=cpu["total_ns"] / total,
        optimistic_ratio=stock_ns / rest,
    )


def main():
    report = {}
    for graph, digest in SOURCES.items():
        path = ASSETS / digest
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(path)
        with tarfile.open(path) as archive:
            traces = json.load(archive.extractfile("results.json"))
        count = 8 if graph == "eight" else 1
        for mode in (
            ["gpu"] if count == 8 else ["typed-gpu-native", "resolved-gpu-native"]
        ):
            for phase in ("steady", "cold"):
                groups = traces[phase][1:]
                rows = [account(g, mode, count, phase == "cold") for g in groups]
                if len(rows) != 3:
                    raise ValueError("unexpected screen length")
                times = {
                    key: round(median(r["ms"][key] for r in rows), 3)
                    for key in rows[0]["ms"]
                }
                ratios = {
                    key: round(median(r[key] for r in rows), 4)
                    for key in ("stock_over_gpu", "cpu_over_gpu", "optimistic_ratio")
                }
                report[graph + "-" + mode + "-" + phase] = dict(
                    sha256=digest, median_ms=times, paired=ratios, samples=rows
                )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
