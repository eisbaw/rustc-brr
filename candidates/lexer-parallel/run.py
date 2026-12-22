"""Matched GX10 scheduler comparison at the typed image boundary."""
import importlib.util
import json
import os
from pathlib import Path
import random
import shutil
from statistics import median
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-native"))
spec = importlib.util.spec_from_file_location("native", HERE.parent / "lexer-native/run.py")
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)
from inputs import invoke, write, FORK, require, control, sha
from probe import require_trap

SEED = 94
KERNELS = {"baseline": native.KERNELS,
           "parallel": [*native.KERNELS[:4], "collect", *native.KERNELS[4:]]}
MODES = [f"{schedule}-{mode}" for schedule in KERNELS for mode in ("cpu", "gpu")]


def worker(root, mode):
    schedule, device = mode.split("-")
    return root / schedule / device


def submit(root, d, mode, tag, repeats, option="", error=0):
    path = d / "QIN5.qin"
    out = d / (tag + ".o")
    args = [worker(root, mode), path, out, str(repeats)]
    if option:
        args.append(option)
    wall, _ = invoke(d, tag, args, code=int(bool(error)))
    row = json.loads((d / (tag + ".out")).read_text())
    row["wall_us"] = wall
    require(row["error"] == error and out.exists() == (not error)
            and row["upload_bytes"] == path.stat().st_size
            and len(row["samples_us"]) == repeats, (tag, row))
    if error:
        require(row["output_bytes"] == 0, row)
        return row
    require(sorted(row["bodies"]) == native.BODIES and row["output_bytes"] == out.stat().st_size, row)
    row["sha"] = sha(out.read_bytes())
    if repeats > 1:
        row["warm_us"] = median(row["samples_us"][1:])
    return row


def refusals(root, d, option, error, span=None):
    rows = {m: submit(root, d, m, m + option, 1, option, error) for m in MODES}
    for key in ("owner", "at", "error", "bodies"):
        require(all(row[key] == rows[MODES[0]][key] for row in rows.values()), (key, rows))
    if span:
        q = native.Image(d / "QIN5.qin")
        start, = [a for a, _, f, _ in q.files if q.text(f).endswith("/unescape.rs")]
        site = rows[MODES[0]]["at"]
        require([v - start for v in q.nodes[site][3:5]] == span, (span, site))
    return rows


def execute(root, d, mode, stock):
    row = submit(root, d, mode, mode, 1)
    obj = d / (mode + ".o")
    invoke(d, mode + "-imports", ["nm", "-u", obj])
    require(not (d / (mode + "-imports.out")).read_bytes(), mode)
    invoke(d, mode + "-symbols", ["nm", "-S", obj])
    symbols = (d / (mode + "-symbols.out")).read_text().splitlines()
    require(len(symbols) == len(native.BODIES) and all(" T gpu_" in s for s in symbols), symbols)
    row["client"] = native.execute(d, mode, [f"-Clink-arg={obj}"])
    require(stock["result"] == row["client"]["result"], mode)
    if mode.endswith("-gpu"):
        row["traps"] = [require_trap(d / ("exe-" + mode), d / (f"trap-{mode}-" + s), s)
                        for s in (line.split()[-1] for line in symbols)]
    return row


def timing(root, d, expected, rng):
    pairs = []
    for i in range(3):
        sample = {}
        # Separate process lifetime from steady-state measurements.
        for mode in rng.sample(MODES, len(MODES)):
            row = sample[mode] = {}
            for lifetime, count in (("cold", 1), ("reuse", 12)):
                tag = f"pair-{i}-{mode}-{lifetime}"
                trial = row[lifetime] = submit(root, d, mode, tag, count)
                require(trial["sha"] == expected, (tag, trial))
        pairs.append(sample)
    summary = {k: dict(cold_us=median(p[k]["cold"]["wall_us"] for p in pairs),
                       setup_us=median(p[k]["cold"]["setup_us"] for p in pairs),
                       warm_us=median(p[k]["reuse"]["warm_us"] for p in pairs)) for k in MODES}
    ratios = [p["baseline-gpu"]["reuse"]["warm_us"] / p["parallel-gpu"]["reuse"]["warm_us"]
              for p in pairs]
    print(d.parent.name, summary, ratios, flush=True)
    return dict(pairs=pairs, summary=summary, ratios=ratios, median_ratio=median(ratios))


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="lexer-parallel-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    for schedule, src in (("baseline", native.HERE), ("parallel", HERE)):
        (root / schedule).mkdir()
        info[schedule] = native.lowering.compile_workers(root / schedule, src / "worker.cu")
    os.sched_setaffinity(0, {6})
    info["cpu"] = sorted(os.sched_getaffinity(0))
    write(root / "identity.json", info)
    rng = random.Random(SEED)
    report = dict(seed=SEED)
    for case in ("original", "edited", "loan"):
        d = root / case / "lexer"
        row = report[case] = native.prepare(d, case)
        if case == "loan":
            row["fault"] = refusals(root, d, "", 499, row["E0499"])
            continue
        clients = row["controls"] = {m: execute(root, d, m, row["stock"]) for m in MODES}
        digest = clients["baseline-cpu"]["sha"]
        require(all(v["sha"] == digest for v in clients.values()), "changed native code")
        row["timing"] = timing(root, d, digest, rng)
        write(root / "progress.json", report)
    a, b = report["original"], report["edited"]
    changes = [(x, y) for x, y in zip(a["stock"]["result"], b["stock"]["result"]) if x != y]
    require(changes == [("10 0", "78 0")] and a["stock"]["checksum"] != b["stock"]["checksum"]
            and a["controls"]["parallel-gpu"]["sha"] != b["controls"]["parallel-gpu"]["sha"], changes)
    d = root / "original/lexer"
    report["missing"] = refusals(root, d, "--missing", 404)
    report["whole"] = refusals(root, d, "--all", 95)
    stale = root / "stale"
    stale.mkdir()
    path = stale / "QIN5.qin"
    shutil.copyfile(d / path.name, path)
    native.guards.distort_core(path)
    report["stale"] = refusals(root, stale, "", 95)
    require(not report["stale"]["parallel-gpu"]["bodies"], "accepted wrong core")
    for mode, kernels in KERNELS.items():
        client = a["controls"][mode + "-gpu"]
        trace = report[mode] = native.profile(root / mode, d, client, kernels)
        print(mode, [(k[0], (k[4] - k[3]) / 1000) for k in trace["kernels"]], flush=True)
    write(root / "results.json", report)


if __name__ == "__main__":
    main()
