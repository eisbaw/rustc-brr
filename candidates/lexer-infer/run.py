"""One-upload untyped compiler screen on the full pinned lexer input."""
import json
import os
from pathlib import Path
import random
from statistics import median
import struct
import subprocess
import tempfile
import time

from projection import (CASES, CANONICAL, FAST, FORK, HERE, INVALID, Image,
                        control, control_images, flags_for, invoke, native, projection,
                        require, resolved, sha, write)
from inputs import ENV
import infer_check

MODES = ("cpu", "gpu")
PREFIX = HERE.parent


def compile_workers(root, *, typed="lexer-parallel", resolved="lexer-infer"):
    workers = {}
    for name, folder in (("typed", typed), ("resolved", resolved)):
        d = root / name
        d.mkdir()
        workers[name] = native.lowering.compile_workers(d, PREFIX / folder / "worker.cu")
    mir = root / "mir"
    invoke(root, "build-mir", ["g++", "-x", "c++", "-O3", "-std=c++17", "-fno-strict-aliasing",
                               PREFIX / "lexer-mir/worker.cu", "-o", mir])
    return dict(workers, mir=sha(mir.read_bytes()))


def worker(d, tag, image, mode, *, option=None, error=0, policy="resolved", bodies=native.BODIES):
    obj = d / (tag + ".o")
    path = d / (image + ".qin")
    reps = 1 if error or option else 12
    cmd = [d.parents[1] / policy / mode, path, obj, str(reps)]
    wall, _ = invoke(d, tag, cmd + ([option] if option else []), code=int(bool(error)))
    row = json.loads((d / (tag + ".out")).read_text())
    require(row["error"] == error and obj.exists() != bool(error)
            and row["upload_bytes"] == path.stat().st_size
            and len(row["samples_us"]) == reps, (tag, row.get("error"), row.get("at")))
    row.update(process_us=wall)
    if error:
        require(row["output_bytes"] == 0, tag)
        return row
    require(sorted(row["bodies"]) == bodies and obj.stat().st_size == row["output_bytes"], tag)
    row["sha"] = sha(obj.read_bytes())
    if reps > 1:
        row["warm_us"] = median(row["samples_us"][1:])
    return row


def valid(d, row):
    # Early execution precedes any stock analysis or creation of a local typed
    # control. Only the resolved image and worker are passed to this process.
    for mode in MODES:
        row[mode] = worker(d, mode, "QIN4", mode)
    require(row["cpu"]["sha"] == row["gpu"]["sha"], d)


def oracle(d, row, case, flags):
    root = d.parents[1]
    row.update(control_images(d, case, flags))
    q = Image(d / "QIN5.qin")
    row["reference"] = infer_check.stock(d, q, (root / "core.out").read_text().splitlines())
    invoke(d, "mir", [root / "mir", d / "QIN5.qin", d / "typed.lir"])
    for mode in MODES:
        facts = worker(d, "facts-" + mode, "QIN4", mode, option="--facts")
        require(facts["sha"] == row["gpu"]["sha"], mode)
        row["compare-" + mode] = infer_check.compare(d, facts)
        tag = "typed-" + mode
        row[tag] = worker(d, tag, "QIN5", mode, policy="typed")
        require(row[tag]["sha"] == row["gpu"]["sha"], (tag, "typed vs resolved object"))
    gpu = row["gpu"]
    invoke(d, "symbols", ["nm", "-S", d / "gpu.o"])
    symbols = [s.split() for s in (d / "symbols.out").read_text().splitlines()]
    require(len(symbols) == 9 and all(s[-2] == "T" for s in symbols), symbols)
    gpu["client"] = native.execute(d, "gpu", [f"-Clink-arg={d / 'gpu.o'}"])
    require(gpu["client"]["result"] == row["stock"]["result"], case)
    gpu["traps"] = [native.require_trap(d / "exe-gpu", d / ("trap-" + s[-1]), s[-1]) for s in symbols]
    print(case, row["compare-gpu"], "warm µs", [row[k]["warm_us"] for k in
          ("cpu", "gpu", "typed-cpu", "typed-gpu")], flush=True)


def invalid(d, row, case, flags):
    code = int(INVALID[case][1:])
    for mode in MODES:
        row[mode] = worker(d, mode, "QIN4", mode, error=code)
    row.update(control_images(d, case, flags))
    im = Image(d / "QIN4.qin")
    start, = [a for a, _, f, _ in im.files if im.text(f).endswith("/unescape.rs")]
    for mode in MODES:
        span = [v - start for v in im.nodes[row[mode]["at"]][3:5]]
        require(span == row["diagnostic"]["span"], (case, span, row["diagnostic"]))
    print(case, row["diagnostic"], flush=True)


def reject(d, row):
    for mode in MODES:
        refused = d / ("prefilled-" + mode + ".o")
        _, log = invoke(d, "prefilled-" + mode, [d.parents[1] / "resolved" / mode,
                         d / "QIN5.qin", refused], code=2)
        require(not refused.exists() and "expected untyped QIN4" in log, log)
        row["all-" + mode] = worker(d, "all-" + mode, "QIN4", mode, option="--all", error=95)
        row["missing-" + mode] = worker(d, "missing-" + mode, "QIN4", mode, option="--missing", error=404)
    require(row["all-cpu"]["owner"] == row["all-gpu"]["owner"], "first rejection")
    path = d / "QIN4.qin"
    q = Image(path)
    # Keep the name and signature but attach Iterator::next to a different
    # declaring trait. A worker relying only on the name would still emit.
    altered = bytearray(path.read_bytes())
    j, = [j for j, c in enumerate(q.candidates) if c[1] == 11309]
    pos = len(altered) - 36 * (len(q.candidates) - j) + 8
    require(struct.unpack_from("<I", altered, pos)[0] == 11307, "unexpected Iterator")
    struct.pack_into("<I", altered, pos, 0)
    (d / "trait.qin").write_bytes(altered)
    for mode in MODES:
        row["trait-" + mode] = worker(d, "trait-" + mode, "trait", mode, error=599)


def providers(d, flags):
    diag = d.parent / "providers/lexer"
    diag.mkdir(parents=True)
    projection.project(diag, FORK, flags, "trace", "QIN4", extra=CANONICAL, trace=True)
    require((diag / "trace.qin").read_bytes() == (d / "QIN4.qin").read_bytes(), "changed projection")
    report = projection.resolved.check_providers(diag)
    for name, query in {"host": "typeck_root", "mir": "mir_built", "thir": "thir_body",
                        "loan": "mir_borrowck", "mono": "collect_and_partition_mono_items"}.items():
        projection.project(diag, FORK, flags, name, "QIN4", extra=CANONICAL,
                           fault="forbidden host query " + query)
    return report


def latency(d, flags, expected, *, declarations=b""):
    # Replay fresh compiler and worker processes back to back with no
    # intervening input check. Validate the output only after the stop time.
    rng = random.Random(97)
    rows = []
    projection.project(d, FORK, flags, "fast", extra=FAST)
    commands = {p: json.loads((d / f"{tag}.json").read_text())
                for p, tag in [("typed", "fast"), ("resolved", "QIN4")]}
    for i in range(4):
        for policy, mode in rng.sample([(p, m) for p in commands for m in MODES], 4):
            config = commands[policy]
            name = f"wall-{i}-{policy}-{mode}"
            qin, obj = d / (name + ".qin"), d / (name + ".o")
            cmd = [d.parents[1] / policy / mode, qin, obj, "1"]
            extra = dict(config["extra"], RUSTC_GPU_QUERY_INPUT=str(qin))
            env = dict(ENV, **extra)
            begin = time.monotonic_ns()
            compiler = subprocess.run(config["cmd"], env=env, capture_output=True, timeout=60, check=True)
            trailer = declarations if policy == "resolved" else b""
            if trailer:
                with qin.open("ab") as f:
                    f.write(trailer)
            mid = time.monotonic_ns()
            result = subprocess.run(cmd, env=ENV, capture_output=True, timeout=60, check=True)
            end = time.monotonic_ns()
            reference = "fast.qin" if policy == "typed" else "QIN4.qin"
            require(qin.read_bytes() == (d / reference).read_bytes() + trailer and
                    sha(obj.read_bytes()) == expected, name)
            rows.append(dict(index=i, policy=policy, mode=mode, command=cmd, projection=config["cmd"],
                             extra=extra, log=compiler.stderr.decode(), worker=json.loads(result.stdout),
                             wall_us=(end - begin) / 1000, projection_us=(mid - begin) / 1000))
            qin.unlink()
    return rows


def profile(root, d, row, image="QIN4.qin", *, backend=None):
    out = root / "trace.o"
    path = d / image
    invoke(root, "nsys", ["nsys", "profile", "--trace=cuda", "--sample=none",
        "--cpuctxsw=none", "--export=sqlite", "-o", root / "device",
        root / "resolved/gpu", path, out, "1"])
    require(sha(out.read_bytes()) == row["sha"], "changed traced object")
    names = ["mirrorSites", "loadSchema", "signatures", "inferOwners", "publishAdjustments",
             "propagateErrors", "lowerBodies"]
    names.extend(backend or ["visit", "collect", "requests", "select", "sizeBodies", "linkObject", "encode"])
    return native.lowering.check_profile(root, path, row["terminal_bytes"], names)


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="lexer-infer-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    info["schema"] = infer_check.external(root)
    info["compilers"] = compile_workers(root)
    os.sched_setaffinity(0, {6})
    info["cpu"] = sorted(os.sched_getaffinity(0))
    write(root / "identity.json", info)
    report = {}
    for case in CASES:
        d = root / case / "lexer"
        flags = flags_for(d, case)
        row = report[case] = dict(resolved=resolved(d, flags))
        if case in INVALID:
            invalid(d, row, case, flags)
        else:
            valid(d, row)
            oracle(d, row, case, flags)
            if case == "original":
                row["providers"] = providers(d, flags)
                reject(d, row)
                report["device"] = profile(root, d, row["gpu"])
            if case in ("original", "edited"):
                row["latency"] = latency(d, flags, row["gpu"]["sha"])
        write(root / "progress.json", report)

    base = report["original"]
    require(len({report[k]["gpu"]["sha"] for k in CASES[:4]}) == 4 and
            len({report[k]["stock"]["checksum"] for k in CASES[:4]}) == 4, "invisible edit")
    def targets(case):
        q = Image(root / case / "lexer/QIN5.qin")
        return {i: t[4:6] for i, t in enumerate(q.typed) if t[5] and q.nodes[i][0] in native.BODIES}
    a, b = targets("original"), targets("method")
    changes = [(i, a[i], b[i]) for i in a if a[i] != b[i]]
    require(len(changes) == 1 and changes[0][1:] == ((0, 37), (0, 38)), changes)
    require(base["compare-gpu"]["captures"] == 3 and
            report["capture"]["compare-gpu"]["captures"] == 2, "stale capture")
    report["changed_selection"] = changes
    write(root / "results.json", report)
    print("verified", changes, "kernel µs", report["device"]["kernel_us"])


if __name__ == "__main__":
    main()
