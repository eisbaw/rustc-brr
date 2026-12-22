"""Map physical nonce to issuing thread, CUDA stream and all kernel timestamps."""
from collections import defaultdict
import sqlite3

from resident import require, sha
from activity import overlap_us

PREFIX = {
    "GPU4": ["optimize", "lower_memory"],
    "GPU6": ["discover", "specialize", "check_typed", "optimize", "lower_memory"],
    "GPU7": ["simplify", "lower_wide"],
    "HIR1": ["compile", "optimize", "lower_memory"],
    "SRC5": [],
    "SRC4": ["frame", "lex_files", "resolve_modules", "lower_bundle", "optimize", "lower_memory"],
    "SRC1": ["lex_lines", "catalog", "evaluate_constants", "parse_bodies", "seal", "compile",
             "optimize", "lower_memory"],
}


PREFIX["SRC2"] = PREFIX["SRC1"]
PREFIX["SRC6"] = ["lex_lines", "parse_entry", *PREFIX["SRC1"][1:5], "resolve_entry",
                  *PREFIX["SRC1"][5:]]


def inspect(service, wall_ns):
    rows = service.rows()
    launches = defaultdict(list)
    copies = defaultdict(list)
    with sqlite3.connect(f"file:{service.path}/device.sqlite?mode=ro", uri=True) as db:
        records = db.execute("""
            SELECT r.globalTid,k.contextId,k.streamId,k.start,k.end,s.value,k.gridX,k.blockX
            FROM CUPTI_ACTIVITY_KIND_KERNEL k
            JOIN CUPTI_ACTIVITY_KIND_RUNTIME r ON k.correlationId=r.correlationId
            JOIN StringIds s ON k.shortName=s.id ORDER BY r.start
        """).fetchall()
        total, processes = db.execute(
            "SELECT count(*), count(distinct globalPid) FROM CUPTI_ACTIVITY_KIND_KERNEL").fetchone()
        for stream, kind, size, end in db.execute(
                "SELECT streamId,copyKind,bytes,end FROM CUPTI_ACTIVITY_KIND_MEMCPY ORDER BY start"):
            require(kind == 1, "intermediate host transfer")
            copies[stream].append((size, end))
    require(processes == 1 and len(records) == total and len({r[1] for r in records}) == 1,
            "incomplete trace or multiple CUDA contexts")
    for tid, _, stream, *activity in records:
        launches[tid & 0xffffff].append((stream, *activity))
    slots, kernels = {}, []
    for row in rows:
        key = bytes.fromhex(row["magic"])[::-1].decode()
        names = PREFIX[key]+["plan", "write_object", "publish"]
        if key == "SRC6":
            names[-3:-1] = ["plan_executable", "link_executable"]
            if service.settings.get("GPU_SOURCE_SCAN") == "1":
                names[names.index("seal")] = "seal_offsets"
                i = names.index("catalog")
                names[i:i+1] = ["mark_tiles", "catalog_tiles"]
        mask = (row["flags"] >> 3) & 31
        summary = mask & 1 and key != "GPU7"
        if summary or (mask & 22):
            names[-4:-4] = (["summaries"] if summary else []) + ["transform"]
        if key == "SRC6" and service.settings.get("GPU_COLD_PACK") == "1":
            names.insert(names.index("lower_memory"), "pack_offsets")
        if key == "SRC5":
            names = ["lex_lines", "export_literal"]
        group = launches[row["tid"]][:len(names)]
        del launches[row["tid"]][:len(names)]
        require([r[3] for r in group] == names, group)
        stream = group[0][0]
        size, finish = copies[stream].pop(0)
        require(finish <= group[0][1] and size == row["upload"], row)
        for actual, start, end, kernel, grid, block in group:
            require(slots.setdefault(row["slot"], (stream, row["tid"])) ==
                    (actual, row["tid"]), "thread or stream mismatch")
            kernels.append((row["nonce"], start, end, stream, kernel, grid, block))
    require(not any(copies.values()) and len(kernels) == total and
            len({v[0] for v in slots.values()}) == len(slots), "unbound activity")
    overlap = overlap_us([k[:3] for k in kernels])
    if service.stats["mode"] == "serial":
        require(not overlap, "serialized negative control overlapped")
    union = last = 0
    for _, start, end, *_ in sorted(kernels, key=lambda x:x[1]):
        union += max(0, end-max(start,last))
        last = max(end,last)
    return dict(overlap_us=overlap, kernel_union_ns=union, fraction=union/wall_ns,
                kernels=kernels, slots=slots, trace=sha((service.path/"device.nsys-rep").read_bytes()))
