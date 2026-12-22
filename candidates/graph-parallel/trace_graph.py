"""Reconcile CUPTI launches with serial request order on each service thread."""

from collections import defaultdict
import sqlite3

# Only resolved LPB1, both source paths and the fused executable are admitted.
KERNELS = {
    "bench_input": "lex_lines export_literal",
    "unicode_xid": "frame lex_files resolve_modules lower_bundle optimize summaries transform lower_memory plan write_object publish",
    "rustc_lexer": (
        "mirrorSites loadSchema signatures inferOwners publishAdjustments propagateErrors "
        "lowerBodies visit collect obligations requests select verifyFixups optimizeIterator "
        "sizeBodies linkObject encode deriveBodies assembleDerives exportLibrary "
        "runtimeLocals runtimeBlocks runtimeLayout runtimeEncode runtimeSeal"
    ),
    "compiler": (
        "simplify transform lower_wide plan write_object selectArchives catalogDefinitions "
        "resolveSymbols emitDynamic copySections applyRelocations indexFrames commitImage publish"
    ),
}


def records(srv):
    with sqlite3.connect(f"file:{srv.path}/device.sqlite?mode=ro", uri=True) as db:
        rows = db.execute("""
            SELECT r.globalTid,r.start,k.contextId,k.streamId,k.start,k.end,s.value,
                k.gridX,k.blockX,k.correlationId
            FROM CUPTI_ACTIVITY_KIND_KERNEL k
            JOIN CUPTI_ACTIVITY_KIND_RUNTIME r ON k.correlationId=r.correlationId
            JOIN StringIds s ON k.shortName=s.id ORDER BY r.start
        """).fetchall()
        total, processes, pid = db.execute(
            "SELECT count(*), count(distinct globalPid), min(globalPid) FROM CUPTI_ACTIVITY_KIND_KERNEL"
        ).fetchone()
    if (
        not rows
        or processes != 1
        or ((pid >> 24) & 0xFFFFFF) != srv.pid
        or len(rows) != total
        or len({v[2] for v in rows}) != 1
        or len({v[-1] for v in rows}) != total
    ):
        raise RuntimeError("incomplete CUDA correlation or multiple contexts")
    return rows


def bind(sample, launches):
    threads = defaultdict(list)
    for (
        tid,
        launch,
        context,
        stream,
        start,
        end,
        name,
        grid,
        block,
        correlation,
    ) in launches:
        threads[tid & 0xFFFFFF].append(
            dict(
                launch_ns=launch,
                context=context,
                stream=stream,
                start_ns=start,
                end_ns=end,
                name=name,
                grid=grid,
                block=block,
                correlation=correlation,
            )
        )
    jobs = {}
    for target in sample["targets"]:
        for unit, event in target["physical"].items():
            nonce = int(event["nonce"])
            if nonce in jobs:
                raise RuntimeError("duplicate physical nonce")
            jobs[nonce] = dict(
                tag=target["tag"],
                unit=unit,
                tid=int(event["tid"]),
                begin=int(event["begin"]),
                kernels=[],
            )
    members = {r["nonce"]: r for r in sample.get("batches", [])}
    lexer = sample.get("lexer_grids", {})
    groups = defaultdict(dict)
    for n, r in members.items():
        if jobs[n]["unit"] != "unicode_xid":
            raise RuntimeError("wrong batch member")
        groups[r["leader"]][r["index"]] = n
    kernels = []
    for n in sorted(jobs, key=lambda n: jobs[n]["begin"]):
        job = jobs[n]
        expected = KERNELS[job["unit"]].split()
        if (sample["mode"] == "indexed" or sample.get("indexed")) and job[
            "unit"
        ] == "unicode_xid":
            expected[2:4] = (
                "countTiles prefixTiles indexTokens resolveIndexed lowerBodies lowerRows".split()
            )
        if sample.get("codegen") and job["unit"] == "compiler":
            expected.insert(0, "inlineGraph")
        if sample.get("codegen") and job["unit"] == "rustc_lexer":
            expected.insert(expected.index("sizeBodies"), "inlineCalls")
        if n in members:
            expected[2:4] = ["groupModules"] if n in groups else []
        is_lexer = bool(lexer) and job["unit"] == "rustc_lexer"
        if is_lexer:
            expected = ["stage"] * len(expected) if n in lexer else []
        queue = threads[job["tid"]]
        group = queue[: len(expected)]
        if [r["name"] for r in group] != expected:
            raise RuntimeError((job, expected, group))
        del queue[: len(expected)]
        for stage, kernel in enumerate(group):
            owners = [n]
            if is_lexer:
                owners = lexer[n]
                kernel["name"] = KERNELS["rustc_lexer"].split()[stage]
                if kernel["grid"] != len(owners):
                    raise RuntimeError(("wrong number of lexer units", kernel))
            if kernel["name"] == "groupModules":
                owners = [groups[n][i] for i in range(len(groups[n]))]
                if kernel["grid"] != len(owners) or kernel["block"] != 32:
                    raise RuntimeError(
                        ("wrong block to request mapping", kernel, owners)
                    )
            # The participant list is in blockIdx.x order. Count each physical
            # launch once even if multiple jobs receive work from its blocks.
            for owner in owners:
                jobs[owner]["kernels"].append(len(kernels))
            kernels.append(dict(kernel, issuer=n, owners=owners))
    if any(threads.values()) or len(kernels) != len(launches):
        raise RuntimeError("unclaimed launch")
    if lexer:
        expected = KERNELS["rustc_lexer"].split()
        for job in jobs.values():
            if job["unit"] == "rustc_lexer":
                stages = [kernels[i] for i in job["kernels"]]
                if [k["name"] for k in stages] != expected or any(
                    a["end_ns"] > b["start_ns"] for a, b in zip(stages, stages[1:])
                ):
                    raise RuntimeError(("incomplete or unordered lexer grid", job))
    for n in members:
        stages = sorted(
            (kernels[i] for i in jobs[n]["kernels"]), key=lambda k: k["start_ns"]
        )
        if (
            [k["name"] for k in stages]
            != [
                "frame",
                "lex_files",
                "groupModules",
                *KERNELS["unicode_xid"].split()[4:],
            ]
            or stages[1]["end_ns"] > stages[2]["start_ns"]
            or stages[2]["end_ns"] > stages[3]["start_ns"]
        ):
            raise RuntimeError(("missing grouped dependency fence", n, stages))
    return jobs, kernels


def measure(sample, launches):
    jobs, kernels = bind(sample, launches)
    # A single multi-block launch is not evidence that two kernels overlap.
    # Require two active launches attributable to different targets.
    events = []
    for i, k in enumerate(kernels):
        if k["end_ns"] <= k["start_ns"]:
            raise RuntimeError(k)
        events.extend(((k["start_ns"], 1, i), (k["end_ns"], -1, i)))
    union = overlap = any_overlap = last = peak = 0
    active = set()
    for t, op, i in sorted(events):
        if active:
            union += t - last
        if len(active) > 1:
            any_overlap += t - last
            tags = {jobs[n]["tag"] for a in active for n in kernels[a]["owners"]}
            if len(tags) > 1:
                overlap += t - last
        if op == 1:
            active.add(i)
        else:
            active.remove(i)
        peak = max(peak, len(active))
        last = t
    if sample["mode"] == "serial" and any_overlap:
        raise RuntimeError("serial worker overlapped kernels")
    return dict(
        jobs=jobs,
        kernels=kernels,
        peak_kernels=peak,
        kernel_union_ns=union,
        overlap_ns=any_overlap,
        cross_target_overlap_ns=overlap,
        grouped_ns=sum(
            k["end_ns"] - k["start_ns"] for k in kernels if k["name"] == "groupModules"
        ),
    )
