"""Reconcile Cargo binary identities to CUDA activity in one process."""

from collections import defaultdict, Counter
import sqlite3

from inputs import require, sha

LEXER = "mirrorSites resolvePlaces lowerBodies visit collect obligations requests select verifyFixups optimizeIterator sizeBodies linkObject encode deriveBodies assembleDerives exportLibrary".split()
PROGRAM = "simplify transform lower_wide plan write_object publish".split()


def trace(srv, row):
    path = srv.path
    with sqlite3.connect(f"file:{path}/device.sqlite?mode=ro", uri=True) as db:
        ops = db.execute("""SELECT value,k.start,k.end,k.contextId,k.streamId,r.globalTid,k.globalPid
            FROM CUPTI_ACTIVITY_KIND_KERNEL k JOIN CUPTI_ACTIVITY_KIND_RUNTIME r ON k.correlationId=r.correlationId
            JOIN StringIds ON shortName=id ORDER BY k.start""").fetchall()
        copies = db.execute("""SELECT copyKind,bytes,start,end,contextId,streamId FROM CUPTI_ACTIVITY_KIND_MEMCPY
            ORDER BY start""").fetchall()
        count = db.execute(
            "SELECT COUNT(*) FROM CUPTI_ACTIVITY_KIND_KERNEL"
        ).fetchone()[0]
    split = len(LEXER)
    require(
        count == len(ops) == split + 8 * len(PROGRAM)
        and len({k[6] for k in ops}) == 1
        and len({k[3] for k in ops} | {c[4] for c in copies}) == 1,
        ops,
    )
    require(
        [k[0] for k in ops[:split]] == LEXER
        and all(k[5] & 0xFFFFFF == int(row["library"]["tid"]) for k in ops[:split]),
        "lexer trace",
    )
    worker = row["receipt"]["worker"]
    require(
        len(copies) == 10
        and [c[:2] for c in copies[:2]]
        == [(1, worker["upload_bytes"]), (2, worker["terminal_bytes"])]
        and copies[0][3] <= ops[0][1]
        and ops[split - 1][2] <= copies[1][2] <= copies[1][3] <= copies[2][2],
        "lexer transfer",
    )
    launches = defaultdict(list)
    uploads = defaultdict(list)
    for k in ops[split:]:
        launches[k[5] & 0xFFFFFF].append(k)
    for c in copies[2:]:
        uploads[c[5]].append(c)
    mapping = {}
    intervals = []
    for name, p in sorted(
        row["programs"].items(), key=lambda x: x[1]["physical"]["begin"]
    ):
        hit = p["physical"]
        queue = launches[hit["tid"]]
        group = queue[: len(PROGRAM)]
        del queue[: len(PROGRAM)]
        require(
            [k[0] for k in group] == PROGRAM and len({k[4] for k in group}) == 1, name
        )
        stream = group[0][4]
        transfer = uploads[stream].pop(0)
        require(transfer[:2] == (1, hit["upload"]) and transfer[3] <= group[0][1], name)
        mapping[name] = dict(
            stream=stream, nonce=hit["nonce"], kernels=group, upload=transfer
        )
        for k in group:
            intervals.extend([(k[1], 1, name), (k[2], -1, name)])
    require(
        not any(uploads.values()) and not any(launches.values()), "unaccounted activity"
    )
    widths = Counter()
    live = set()
    last = 0
    for at, sign, name in sorted(intervals):
        if live and at > last:
            widths[len(live)] += at - last
        last = at
        if sign > 0:
            require(name not in live, name)
            live.add(name)
        else:
            live.remove(name)
    require(not live and (row["mode"] != "serial" or max(widths) == 1), widths)
    print(
        "CUPTI",
        row["mode"],
        dict(widths),
        "arrival spread us",
        row["arrival_spread_us"],
    )
    return dict(
        concurrency_ns=widths,
        targets=mapping,
        lexer=ops[:split],
        transfers=copies,
        trace=sha((path / "device.nsys-rep").read_bytes()),
    )
