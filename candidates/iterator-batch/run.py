"""Profile whole independent iterator units with fixed-order admission and matched code."""
from collections import Counter, defaultdict
import importlib.util
import json
import math
import os
from pathlib import Path
import random
import sqlite3
from statistics import median
import tempfile

HERE = Path(__file__).resolve().parent
SINGLE = HERE.parent / "lexer-iterator"
spec = importlib.util.spec_from_file_location("iterator", SINGLE / "run.py")
itr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(itr)
from inputs import control, FORK, invoke, require, sha, STOCK, unicode_source, write

WIDTHS = (1, 2, 3, 4, 5, 8)
REPEATS = 11
POLICIES = dict(cpu=["serial", "multicore"], gpu=["serial", "streams", "grouped"])


def prepare(root):
    dep = root / "libunicode_xid.rlib"
    invoke(root, "dep", [STOCK, "--edition=2015", "--crate-name=unicode_xid",
           "--crate-type=lib", "-O", "-Cpanic=abort", "-Cembed-bitcode=no", "--cfg",
           'feature="default"', unicode_source("unicode-xid", "0.2.6"), "-o", dep])
    inputs = []
    for i in range(9):
        d = root / str(i) / "lexer"
        case = "original" if not i else "loan" if i == 8 else "edited"
        flags = itr.source(d, case, dep)
        if 1 < i < 8:
            itr.tokens.replace(flags[0], itr.EDIT[1], f"if input.len() <= {i} {{")
        projection = itr.lowering.projection.project(d, FORK, flags, "QIN5")
        qin = d / "QIN5.qin"
        row = dict(id=i, file=qin, input=sha(qin.read_bytes()), source=sha(flags[0].read_bytes()),
                   projection=projection)
        # TASK-101 workers run in their own processes before any batching.
        for mode in POLICIES:
            row[mode] = itr.tokens.compile_graph(root / "single", d, mode,
                error=499 if case == "loan" else 0, bodies=itr.BODIES)
        if case == "loan":
            _, log = invoke(d, "invalid", [STOCK, *flags, "--emit=metadata", "--error-format=json",
                                          "-o", d / "unexpected.rmeta"], code=1)
            require(row["cpu"]["E0499"] == row["gpu"]["E0499"] ==
                    itr.tokens.native.guards.primary(log, "E0499", flags[0]), row)
        else:
            require(row["cpu"]["sha"] == row["gpu"]["sha"], "single object mismatch")
            lib = d / "librustc_lexer.rlib"
            invoke(d, "library", [STOCK, *flags, "-o", lib])
            row["stock"] = itr.execute(d, "stock", dep)
            row["client"] = itr.execute(d, "cpu", dep)
        inputs.append(row)
    for k in ("input", "source"):
        require(len({x[k] for x in inputs}) == len(inputs), k)
    require(len({x["gpu"]["sha"] for x in inputs[:-1]}) == 8, "duplicate native code")
    return inputs


def overlap(blocks, width):
    """Sweep half-open block intervals. Simultaneous blocks of a unit count only once."""
    events = defaultdict(list)
    lanes = Counter()
    for unit, name, block, start, end, active in blocks:
        require(0 <= unit < width and 0 <= start <= end and active >= 0, (unit, name, block))
        if active and end > start:
            events[name].extend(((start, 1, unit), (end, -1, unit)))
            lanes[name] = max(lanes[name], active)
    result = {}
    for name, changes in events.items():
        current = Counter()
        ns = Counter()
        previous = 0
        for t, delta, unit in sorted(changes):
            if current and t > previous:
                ns[len(current)] += t - previous
            current[unit] += delta
            if not current[unit]:
                del current[unit]
            previous = t
        require(not current and ns, name)
        result[name] = dict(width_ns=ns, simultaneous_ns=sum(ns.values()) - ns[1],
                            peak=max(ns), max_lanes=lanes[name])
    require(result, "empty clock trace")
    return result


def percentile(values, p):
    return sorted(values)[math.ceil(len(values)*p)-1]


def analyze(out, record, inputs, mode, repeats, *, variants=(0, 1),
            bodies=itr.BODIES, kernels=itr.tokens.KERNELS):
    width = len(inputs)
    expected = {(policy, variant) for policy in POLICIES[mode] for variant in variants}
    samples = defaultdict(dict)
    for s in record["samples"]:
        key = s["policy"], int(s["parallel"])
        require(len(s["completion_us"]) == width and
                all(0 < t <= s["wall_us"] + 0.1 for t in s["completion_us"]), s)
        require(key in expected and s["rep"] not in samples[key], s)
        samples[key][s["rep"]] = s
    require(samples.keys() == expected, samples.keys())
    for i, (row, item) in enumerate(zip(record["units"], inputs, strict=True)):
        ref = item[mode]
        for k in ("upload_bytes", "terminal_bytes", "error", "output_bytes"):
            require(row[k] == ref[k], (i, k, row[k], ref[k]))
        require(row["arena_bytes"] > row["upload_bytes"], row)
        if row["error"]:
            require((row["owner"], row["at"]) == (ref["owner"], ref["at"]), row)
        else:
            require(sorted(row["bodies"]) == bodies, row)
        for policy, variant in expected:
            obj = out / f"{policy}-{variant}-{i}.o"
            require(not obj.exists() if row["error"] else sha(obj.read_bytes()) == ref["sha"], obj)
    traces = {}
    for trial in record.get("traces", []):
        key = trial["policy"], int(trial["parallel"])
        require(key not in traces, key)
        stages = traces[key] = overlap(trial["blocks"], width)
        complete = {(i, stage) for i, unit in enumerate(record["units"]) if not unit["error"]
                    for stage in kernels}
        observed = {(i, stage) for i, stage, _, start, end, lanes in trial["blocks"]
                    if lanes and end > start}
        require(complete <= observed, ("missing nonempty block", complete - observed))
        if key[0] == "serial" or width == 1:
            require(all(s["peak"] == 1 for s in stages.values()), "invalid control overlap")
    require(traces.keys() == (expected if mode == "gpu" else set()), traces.keys())
    result = dict(arena_bytes=sum(u["arena_bytes"] for u in record["units"]),
                  setup_us=record["setup_us"], policies={})
    for key in sorted(expected):
        rows = samples[key]
        require(set(rows) == set(range(repeats+1)), (key, rows.keys()))
        times = [rows[i]["wall_us"] for i in range(1, repeats+1)]
        paired = [samples["serial", 0][i]["wall_us"] / t for i, t in enumerate(times, 1)]
        latencies = [t for i in range(1, repeats+1) for t in rows[i]["completion_us"]]
        waits = [t for i in range(1, repeats+1) for t in rows[i]["wait_us"]]
        require(len(waits) == len(latencies), key)
        if width in (3, 5):
            require(all(rows[i]["wait_us"][0] >= 500 for i in range(1, repeats+1)), waits)
        else:
            require(not any(waits), waits)
        total = [a + b for a, b in zip(waits, latencies, strict=True)]
        result["policies"]["%s-%d" % key] = dict(wall_us=median(times), paired=paired,
            wait_us=median(waits), total_p50_us=median(total), total_p95_us=percentile(total, .95),
            speedup=median(paired), units_per_s=1e6*width/median(times),
            p50_us=median(latencies), p95_us=percentile(latencies, .95), stages=traces.get(key))
    return result


def trial(root, tag, inputs, mode, repeats):
    out = root / tag / mode
    out.mkdir(parents=True)
    timeout = 500 if len(inputs) in (3, 5) else 0
    wall, _ = invoke(out, "batch", [root / mode, out, str(repeats), *[row["file"] for row in inputs]],
                     extra={"BATCH_ADMISSION_US": str(timeout)})
    record = json.loads((out / "batch.out").read_text())
    result = analyze(out, record, inputs, mode, repeats)
    result.update(process_us=wall, inputs=[r["id"] for r in inputs])
    print(tag, mode, {k: round(v["wall_us"]) for k, v in result["policies"].items()}, flush=True)
    return result


def profile(root, inputs):
    # Two distinct units, six policies, warmup + one replicate. The final
    # diagnostic replays each policy once with its own trace-buffer read.
    d = root / "trace"
    d.mkdir()
    invoke(d, "nsys", ["nsys", "profile", "--trace=cuda", "--sample=none",
        "--cpuctxsw=none", "--export=sqlite", "-o", d / "device",
        root / "gpu", d, "1", *[row["file"] for row in inputs]],
        extra={"BATCH_ADMISSION_US": "0"})
    with sqlite3.connect(f"file:{d}/device.sqlite?mode=ro", uri=True) as db:
        ops = db.execute("""
            SELECT value,gridX,gridY,blockX,k.start,k.end,k.contextId,k.streamId
            FROM CUPTI_ACTIVITY_KIND_KERNEL k JOIN StringIds ON shortName=id
            ORDER BY k.start""").fetchall()
        copies = db.execute("""
            SELECT copyKind,bytes,start,end,streamId FROM CUPTI_ACTIVITY_KIND_MEMCPY
            ORDER BY start""").fetchall()
    require(len(ops) == 300 and len({op[6] for op in ops}) == 1, (len(ops), ops[:2]))
    require(Counter(op[1] for op in ops) == {1: 240, 2: 60}, "unexpected grid widths")
    require(len(copies) == 78, ("transfer count", len(copies)))
    pair = Counter((kind, r["gpu"][key]) for r in inputs
                   for kind, key in [(1, "upload_bytes"), (2, "terminal_bytes")])
    for offset in range(0, 48, 4):
        require(Counter(tuple(c[:2]) for c in copies[offset:offset+4]) == pair, offset)
    for offset in range(48, 78, 5):
        require(Counter(tuple(c[:2]) for c in copies[offset:offset+4]) == pair and
                copies[offset+4][0] == 2, offset)
    return dict(kernels=ops, copies=copies, sha=sha((d / "device.nsys-rep").read_bytes()))


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="iterator-batch-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    (root / "single").mkdir()
    info["affinity"] = sorted(os.sched_getaffinity(0))
    info["single"] = itr.lowering.compile_workers(root / "single", SINGLE / "worker.cu")
    info["workers"] = itr.lowering.compile_workers(root, HERE / "worker.cu", threads=True)
    write(root / "identity.json", info)
    inputs = prepare(root)
    report = dict(inputs=inputs, cases={})
    rng = random.Random(104)
    for width in rng.sample(WIDTHS, len(WIDTHS)):
        report["cases"][width] = {m: trial(root, str(width), inputs[:width], m, REPEATS)
                                  for m in rng.sample(list(POLICIES), 2)}
        write(root / "progress.json", report)
    mixed = inputs[:3] + [inputs[8]] + inputs[4:8]
    report["cases"]["mixed"] = {m: trial(root, "mixed", mixed, m, 2) for m in POLICIES}
    report["device"] = profile(root, inputs[:2])
    write(root / "results.json", report)
    print("width eight grouped speedup", report["cases"][8]["gpu"]["policies"]["grouped-1"]["speedup"])


if __name__ == "__main__":
    main()
