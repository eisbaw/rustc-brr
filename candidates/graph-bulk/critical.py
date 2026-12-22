"""Reschedule a fresh Cargo build with no time spent servicing its GPU requests."""

from statistics import median
import re

PARENTS = {
    "unicode_xid": (),
    "bench_input": (),
    "rustc_lexer": ("unicode_xid",),
    "compiler": ("rustc_lexer", "bench_input"),
}
MAX_FULL_US = 10000


def check(ok, details):
    if not ok:
        raise ValueError(details)


def union(intervals):
    end = total = 0
    for a, b in sorted(intervals):
        check(a <= b, (a, b))
        total += max(0, b - max(a, end))
        end = max(b, end)
    return total


def schedule(sample):
    """Hold dispatch gaps and host costs fixed. Recompute the final target, too.

    For eight targets each Cargo runs with one job. Preserve the observed
    job order as resource edges. For one target the independent input may
    overlap the Unicode and lexer chain. Do not double count overlapping work.
    """
    targets = sample["targets"]
    width = len(targets)
    check(width in (1, 8) and sample["width"] == width, sample["label"])
    start = sample["charge_start_ns"] if width > 1 else targets[0]["charge_start_ns"]
    end = max(t["cargo_exit_ns"] for t in targets)
    check(sample["through_cargo_ns"] == end - start, sample["label"])
    spans = []
    seen = set()
    rows = []
    for t in targets:
        units = t["units"]
        check(set(units) == set(t["physical"]) == set(PARENTS), t["tag"])
        times = {}
        order = sorted(units, key=lambda k: units[k]["begin_ns"])
        for i, k in enumerate(order):
            u = units[k]
            e = t["physical"][k]
            nonce = int(e["nonce"])
            check(nonce > 0 and nonce not in seen, ("duplicate nonce", nonce))
            seen.add(nonce)
            a, b = int(e["begin"]) * 1000, int(e["complete"]) * 1000
            sent = int(e["sent"]) * 1000
            begin, finish = u["begin_ns"], u["published_ns"]
            check(
                start <= t["cargo_start_ns"] <= begin <= sent + 999
                and sent <= a <= b <= finish <= t["cargo_exit_ns"],
                (k, nonce),
            )
            check(
                (sent, a, b)
                == tuple(
                    1000 * u[key]
                    for key in ("sent_us", "worker_begin_us", "worker_complete_us")
                ),
                nonce,
            )
            spans.append((a, b))
            deps = set(PARENTS[k])
            if width > 1 and i:
                deps.add(order[i - 1])
            check(deps <= times.keys(), (k, deps))
            release = max(
                (units[j]["published_ns"] for j in deps), default=t["cargo_start_ns"]
            )
            check(release <= begin, (k, release, begin))
            gap = begin - release

            def ready(key):
                return (
                    max((times[j][key] for j in deps), default=t["cargo_start_ns"])
                    + gap
                )

            times[k] = dict(
                parents=sorted(deps),
                dispatch_gap_ns=gap,
                service_ns=b - a,
                wait_ns=a - sent,
                instant_ns=ready("instant_ns") + finish - begin - (b - a),
                no_wait_ns=ready("no_wait_ns") + finish - begin - (b - sent),
            )
        tail = t["cargo_exit_ns"] - units["compiler"]["published_ns"]
        rows.append(
            dict(
                tag=t["tag"],
                times=times,
                wall_ns=t["cargo_exit_ns"] - start,
                instant_ns=times["compiler"]["instant_ns"] + tail - start,
                no_wait_ns=times["compiler"]["no_wait_ns"] + tail - start,
            )
        )
    instant = max(x["instant_ns"] for x in rows)
    no_wait = max(x["no_wait_ns"] for x in rows)
    check(0 < no_wait <= instant <= end - start, sample["label"])
    return dict(
        targets=rows,
        instant_ns=instant,
        no_wait_ns=no_wait,
        worker_union_ns=union(spans),
        wall_ns=end - start,
        worker_ceiling=(end - start) / instant,
    )


def pressure(sample):
    def total(when):
        return int(re.search(r"^full .*total=(\d+)$", sample[when]["memory"], re.M)[1])

    delta = total("after") - total("before")
    check(delta >= 0, "PSI reset")
    return delta


def summary(groups):
    out = {}
    for mode in groups[0]:
        rows = [g[mode] for g in groups]
        walls = [s["through_cargo_ns"] for s in rows]
        peers = "stock-cache" if mode.endswith("-cache") else "stock"
        stock = [g[peers]["through_cargo_ns"] for g in groups]
        psi = [pressure(s) for s in rows]
        data = out[mode] = dict(
            wall_ms=median(walls) / 1e6,
            full_psi_us=psi,
            stock_ratio=median(a / b for a, b in zip(stock, walls)),
            runtime_ratio=median(
                t["runtime_median_ns"] / g[peers]["targets"][i]["runtime_median_ns"]
                for g, s in zip(groups, rows)
                for i, t in enumerate(s["targets"])
            ),
        )
        if mode.startswith("stock"):
            continue
        model = [schedule(s) for s in rows]
        cpu = "cpu-indexed" + ("-cache" if mode.endswith("-cache") else "")
        data.update(
            worker_union_ms=median(x["worker_union_ns"] for x in model) / 1e6,
            instant_worker_ms=median(x["instant_ns"] for x in model) / 1e6,
            instant_worker_and_wait_ms=median(x["no_wait_ns"] for x in model) / 1e6,
            worker_ceiling=median(x["worker_ceiling"] for x in model),
            paired_cpu_ratio=median(
                g[cpu]["through_cargo_ns"] / w for g, w in zip(groups, walls)
            ),
        )
    return dict(
        modes=out,
        low_pressure=all(max(v["full_psi_us"]) <= MAX_FULL_US for v in out.values()),
    )
