"""Correlate compiler requests with actual kernel intervals on the device."""
from collections import defaultdict
import sqlite3


def overlap_us(activities):
    """Union of times covered by at least two distinct requests."""
    events = []
    for nonce, start, end in activities:
        if start >= end:
            raise ValueError("Nonpositive device activity")
        events.extend([(start, 1, nonce), (end, -1, nonce)])
    active = set()
    total = last = 0
    for timestamp, sign, nonce in sorted(events):
        if len(active) >= 2:
            total += timestamp - last
        last = timestamp
        if sign == -1:
            active.remove(nonce)
        elif nonce in active:
            raise ValueError("Simultaneous kernels on one request stream")
        else:
            active.add(nonce)
    return total / 1000


def device_trace(database, requests, serialized):
    """A slot's host thread launches four kernels per request in logged order."""
    launches = defaultdict(list)
    with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as db:
        records = db.execute("""
            SELECT r.globalTid, k.contextId, k.streamId, k.start, k.end, s.value
            FROM CUPTI_ACTIVITY_KIND_KERNEL k
            JOIN CUPTI_ACTIVITY_KIND_RUNTIME r ON k.correlationId=r.correlationId
            JOIN StringIds s ON k.shortName=s.id ORDER BY r.start
        """).fetchall()
        total, = db.execute("SELECT COUNT(*) FROM CUPTI_ACTIVITY_KIND_KERNEL").fetchone()
    if not requests or len(records) != total or total != len(requests)*4:
        raise ValueError(f"Incomplete CUDA launch trace {len(records)}, {total}, {len(requests)}")
    for tid, context, stream, start, end, kernel in records:
        launches[tid & 0xffffff].append((context, stream, start, end, kernel))
    if len({r[1] for r in records}) != 1:
        raise ValueError("Expected one shared CUDA context")
    slots = {}
    kernels = []
    for row in requests:
        nonce, slot, tid = row[0], row[1], row[-1]
        group = launches[tid][:4]
        del launches[tid][:4]
        if [r[-1] for r in group] != ["discover", "compile_instances", "plan_elf", "write_elf"]:
            raise ValueError(f"Unexpected kernels on thread {tid}: {group}")
        for context, stream, start, end, kernel in group:
            if slots.setdefault(slot, (tid, stream)) != (tid, stream):
                raise ValueError("Request moved to a different stream")
            kernels.append((nonce, start, end, stream, kernel))
    if len({stream for tid, stream in slots.values()}) != len(slots):
        raise ValueError("Slots shared a stream")
    overlap = overlap_us([k[:3] for k in kernels])
    if serialized and overlap:
        raise ValueError("Overlap in serialized negative control")
    return dict(overlap_us=overlap, kernels=kernels, slots=slots)
