"""Measure Cargo release latency for the first frozen package with GPU work."""

import json
from pathlib import Path
import random
import shutil
from statistics import median
import tempfile

import baseline
import control
import corpus
import gpu_cargo
from linked import batch
from compare import CPU, order
from scale import paired

PACKAGE = "compiler"
MODES = ["llvm", "fork", "flat1", "cold", "warm"]
UNITS = {"bench_input", "compiler", "rustc_lexer", "unicode_xid"}


def mode_env(mode, target, service, reference):
    env = corpus.build_env(target)
    env["RUSTC"] = str(control.RUSTC if mode == "llvm" else batch.RUSTC)
    if mode in ("llvm", "fork"):
        return env
    workers = {"flat1": CPU, "cold": batch.FRESH, "warm": batch.CLIENT}
    worker = gpu_cargo.capture(reference) if mode == "capture" else workers[mode]
    env.update(RUSTC_GPU_RLIB=gpu_cargo.LEAF, RUSTC_GPU_BACKEND=str(worker))
    if mode == "warm":
        env["GPU_BATCH_SOCKET"] = service["GPU_BATCH_SOCKET"]
    if mode == "flat1":
        env["FLAT_THREADS"] = "1"
    return env


def trial(root, mode, iteration, service, args, expected):
    record = root / f"{iteration}-{mode}"
    record.mkdir()
    reference = root / "reference"
    command = corpus.build_command(PACKAGE, "release")
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        work = shutil.copytree(corpus.SUITE, Path(tmp) / "workspace")
        target = Path(tmp) / "target"
        env = mode_env(mode, target, service, reference)
        log = record / "cargo"
        result = baseline.invoke(command, work, env, log)
        events = map(json.loads, log.with_suffix(".jsonl").read_text().splitlines())
        units = [m for m in events if m["reason"] == "compiler-artifact"]
        names = [u["target"]["name"] for u in units]
        if set(names) != UNITS or len(names) != len(UNITS) or any(u["fresh"] for u in units):
            raise RuntimeError(f"Unexpected units or cache hit in {log}: {names}")
        binary = target / "release" / PACKAGE
        corpus.check_output(binary, args, expected)
        lexer = units[names.index("rustc_lexer")]
        rlib, = [Path(f) for f in lexer["filenames"] if f.endswith(".rlib")]
        if mode in ("llvm", "fork"):
            if "resident_gpu" in control.output("ar", "t", rlib):
                raise RuntimeError(f"GPU member in CPU control: {record}")
        else:
            member = gpu_cargo.archive(record, rlib, mixed=True, capture_dir=reference)
            if member["symbol"] not in control.output("nm", binary):
                raise RuntimeError(f"GPU symbol missing in {record}")
            result.update(member=member)
        sections = control.output("size", "-A", binary).splitlines()
        text_size, = [int(line.split()[1]) for line in sections if line.startswith(".text ")]
        return dict(result, iteration=iteration, mode=mode, units=names,
                    wall_ms=result["wall_ns"] / 1e6, rlib_bytes=rlib.stat().st_size,
                    binary_bytes=binary.stat().st_size,
                    text_bytes=text_size)


def summarize(groups, rng):
    times = {m: [g[m]["wall_ms"] for g in groups] for m in MODES}
    result = {}
    for mode, ms in times.items():
        stats = {key: median(g[mode][key] for g in groups)
                 for key in ("wall_ms", "user_s", "system_s", "maxrss_kib", "binary_bytes",
                             "text_bytes", "rlib_bytes")}
        result[mode] = dict(stats, min_ms=min(ms), max_ms=max(ms))
    for ref, mode in (("llvm", "fork"), ("llvm", "flat1"), ("llvm", "cold"), ("llvm", "warm"),
                      ("fork", "cold"), ("fork", "warm"), ("flat1", "warm"), ("cold", "warm")):
        result[f"{ref}/{mode}"] = paired(times, ref, mode, rng)
    delta = [g["cold"]["wall_ms"] - g["warm"]["wall_ms"] for g in groups]
    boot = sorted(median(rng.choices(delta, k=len(groups))) for _ in range(10_000))
    result["cold_minus_warm_ms"] = dict(median=median(delta), ci95=[boot[249], boot[9749]])
    return result


def main():
    batch.clear_worker_settings()
    root = Path(tempfile.mkdtemp(prefix="cargo-timing-", dir=batch.RUNS))
    print(root, flush=True)
    args, expected = corpus.cases()[PACKAGE]
    rng = random.Random(batch.SEED)
    schedule = order(MODES, rng)
    manifest = batch.manifest()
    manifest.update(snapshot=baseline.snapshot(), cpu=batch.digest(CPU),
                    flat_sources=control.tree_digest(control.ROOT / "candidates/flat-cpu", ["."]),
                    cargo_home=str(baseline.check_cargo_config(root)), jobs=corpus.JOBS, rustflags="",
                    cases=[PACKAGE], modes=MODES, schedule=schedule, selector=gpu_cargo.LEAF,
                    flat_threads=1, service_slots=1, service_delay_us=0)
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2))
    (root / "reference").mkdir()
    reference = trial(root, "capture", -1, {}, args, expected)
    print("Untimed capture", reference["member"], flush=True)
    groups = []
    summary = {}
    with batch.worker(root, "service", 1, 0, summary) as env, \
            (root / "samples.jsonl").open("x", buffering=1) as log:
        for i, sequence in enumerate(schedule):
            group = {}
            for mode in sequence:
                row = trial(root, mode, i, env, args, expected)
                print(json.dumps(row), file=log)
                group[mode] = row
            if i:
                groups.append(group)
            print("Trial", i, sequence, flush=True)
    rows = (root / "service.log").read_text().splitlines()[1:]
    if len(rows) != len(schedule) or any(r.split()[-1] != "1" for r in rows):
        raise RuntimeError(f"Expected {len(schedule)} successful warm dispatches, found {rows}")
    summary.update(dispatches=len(rows), snapshot_after=baseline.snapshot(),
                   results=summarize(groups, rng))
    (root / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary["results"], indent=2))


if __name__ == "__main__":
    main()
