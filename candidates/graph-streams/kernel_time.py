"""Measure elapsed device intervals from correlated CUDA launches.

No sampling or hardware counters. The sum of concurrent launch durations
can exceed elapsed time. Count a grouped grid just once for its unit.
"""

from collections import Counter


def by_unit(jobs, kernels):
    result = {}
    for unit in sorted({job["unit"] for job in jobs.values()}):
        launches = [k for k in kernels if jobs[k["issuer"]]["unit"] == unit]
        durations = Counter()
        changes = []
        streams = {}
        for i, k in enumerate(launches):
            tid = jobs[k["issuer"]]["tid"]
            streams.setdefault(tid, set()).add(k["stream"])
            durations[k["name"]] += k["end_ns"] - k["start_ns"]
            changes.extend(((k["start_ns"], 1, i), (k["end_ns"], -1, i)))
        active = set()
        union = overlap = peak = last = 0
        for now, delta, i in sorted(changes):
            if active:
                union += now - last
            if len(active) > 1:
                tags = {jobs[n]["tag"] for a in active for n in launches[a]["owners"]}
                if len(tags) > 1:
                    overlap += now - last
            if delta == 1:
                active.add(i)
            else:
                active.remove(i)
            last = now
            peak = max(peak, len(active))
        result[unit] = dict(
            threads={tid: sorted(ids) for tid, ids in streams.items()},
            launches=len(launches),
            duration_ns=dict(durations.most_common()),
            union_ns=union,
            cross_target_overlap_ns=overlap,
            peak_kernels=peak,
        )
    return result


def union_ns(intervals):
    end = total = 0
    for a, b in sorted(intervals):
        if b < a:
            raise ValueError("inverted activity interval")
        total += max(0, b - max(end, a))
        end = max(end, b)
    return total


def activity(database):
    """Distinguish device DMA from host API calls, including synchronization.

    Keep the raw intervals. Multiple host threads and device activities can
    overlap, so component times must never be added as a wall estimate.
    """
    import sqlite3

    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as db:
        copies = db.execute(
            "SELECT start,end,bytes,copyKind FROM CUPTI_ACTIVITY_KIND_MEMCPY ORDER BY start"
        ).fetchall()
        runtime = db.execute("""
            SELECT r.start,r.end,s.value FROM CUPTI_ACTIVITY_KIND_RUNTIME r
            JOIN StringIds s ON s.id=r.nameId ORDER BY r.start
        """).fetchall()
        kernels = db.execute(
            "SELECT start,end FROM CUPTI_ACTIVITY_KIND_KERNEL"
        ).fetchall()
    # Restrict host calls to the device work window. Include edge calls only
    # for the part of the call that falls in the window, excluding context startup.
    transfers = [(a, b) for a, b, _, _ in copies]
    device = kernels + transfers
    start, end = min(a for a, _ in device), max(b for _, b in device)
    api = {}
    for a, b, name in runtime:
        if b > start and a < end:
            api.setdefault(name, []).append((max(a, start), min(b, end)))
    return dict(
        first_activity_ns=start,
        last_activity_ns=end,
        kernel_or_copy_ns=union_ns(device),
        copy_ns=union_ns(transfers),
        copy_bytes=sum(n for _, _, n, _ in copies),
        copies=copies,
        api_ns={name: union_ns(times) for name, times in api.items()},
        api_intervals=api,
    )
