"""Measure job policy and HIR scheduling separately from MIR packing on GX10."""
import contextlib
import json
import os
from pathlib import Path
import random
from statistics import median
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import baseline
import control
import corpus
import linked
import real_rust
import scale
from linked import batch

# Inventory 022, >500 dumped bodies, plus the separate regex workload.
LARGE = "serde_core,serde_derive,serde,serde_json,syn,memchr,itertools,regex_syntax"
POLICY = dict(RUSTC_GPU_FRONTEND="adaptive", RUSTC_GPU_LARGE_CRATES=LARGE)
RANK = dict(POLICY, RUSTC_GPU_RANK="1")
AUTO = dict(RUSTC_GPU_PACK="auto")
GROUPED = dict(RUSTC_GPU_PACK="grouped")
TRACE = dict(RUSTC_GPU_PREP_TRACE="1")
FOUR = dict(RUSTC_GPU_FRONTEND="4")


def stages(log, env):
    stderr = log.read_text()
    if "jobserver" in stderr:
        raise RuntimeError(f"Jobserver diagnostic in {log}")
    rows = []
    for line in stderr.splitlines():
        if not line.startswith("GPU_PREP "):
            continue
        _, name, phase, count, jobs, changed, span, setup, work, peak, size = line.split()
        limit = env.get("RUSTC_GPU_FRONTEND", "2")
        if limit == "adaptive":
            limit = "4" if name in LARGE.split(",") else "1"
        if limit == "sync":
            limit = "1"
        if phase == "pack":
            mode = env.get("RUSTC_GPU_PACK")
            expected = mode == "force" or (mode in ("auto", "grouped") and int(count) >= 128 and jobs != "1")
        else:
            expected = "RUSTC_GPU_RANK" in env and int(count) >= 256 and jobs != "1"
        if jobs != limit or changed != str(expected).lower() or int(peak) > int(jobs):
            raise RuntimeError(f"Unexpected schedule in {log}: {line}")
        rows.append(dict(crate=name, phase=phase, count=int(count), jobs=int(jobs),
                         changed=expected, span_ns=int(span), setup_ns=int(setup),
                         work_ns=int(work), peak=int(peak), bytes=int(size)))
    if bool(rows) != ("RUSTC_GPU_PREP_TRACE" in env):
        raise RuntimeError(f"Unexpected or missing profile in {log}")
    return rows


@contextlib.contextmanager
def settings(overrides):
    saved = os.environ.copy()
    try:
        os.environ.update(overrides)
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


def cargo(root, case, controls, rng, samples):
    """Fixed job counts profile overhead. AB/BA blocks compare uninstrumented policies."""
    args, expected = corpus.cases()[case]
    path = root / case
    path.mkdir()
    modes = {k: dict(RUSTC_GPU_FRONTEND=k) for k in ("1", "sync", "2", "4", "8")}
    modes.update(adaptive=POLICY, ranked=RANK)
    for mode, flags in modes.items():
        env = dict(flags, RUSTC=str(batch.RUSTC), **TRACE)
        with settings(env):
            row = baseline.trial(path, case, args, expected, "release", mode)
        row["stages"] = stages(path / f"{case}-release-{mode}.stderr", env)
        if mode == "ranked" and not any(r["changed"] and r["peak"] > 1 for r in row["stages"]):
            raise RuntimeError(f"No parallel cost scheduling observed on {case}")
        samples.append(dict(row, case=case, mode=mode, trial="profile"))
    for i, sequence in enumerate(balanced(controls, rng, 2)):
        for mode in sequence:
            label = f"{i}-{mode}"
            env = controls[mode]
            with settings(env):
                row = baseline.trial(path, case, args, expected, "release", label)
            stages(path / f"{case}-release-{label}.stderr", env)
            samples.append(dict(row, case=case, mode=mode, trial=i))
    print(case, {m: round(median(s["wall_ns"] for s in samples if s["case"] == case
                                 and s["mode"] == m and s["trial"] not in (0, "profile")) / 1e6, 2)
                 for m in controls}, flush=True)


def balanced(controls, rng, blocks):
    yield list(controls)  # excluded warmup
    for _ in range(blocks):
        names = list(controls)
        rng.shuffle(names)
        yield names
        yield names[::-1]


def registry(root, samples):
    controls = {
        "flat": dict(real_rust.environment(real_rust.CPU), FLAT_THREADS="1"),
        "auto": dict(real_rust.environment(batch.FRESH), **AUTO, **RANK),
        "grouped": dict(real_rust.environment(batch.FRESH), **GROUPED, **FOUR),
        "forced": dict(real_rust.environment(batch.FRESH), RUSTC_GPU_PACK="force", **FOUR),
    }
    reference = root / "flat"
    for label, flags in controls.items():
        env = dict(flags, **TRACE)
        row = real_rust.trial(root, label, env, None if label == "flat" else reference,
                              capture=True, edited=label == "auto")
        row["stages"] = stages(root / label / "cargo.stderr", env)
        packed = [s for s in row["stages"] if s["phase"] == "pack"]
        if sorted(s["count"] for s in packed) != [1, 3]:
            raise RuntimeError("Unexpected registry pack coverage")
        real_rust.high_bits(root / label, row["members"])
        for crate in real_rust.LEAVES:
            if (root / label / crate / "request").read_bytes() != (reference / crate / "request").read_bytes():
                raise RuntimeError(f"Request mismatch for {crate} in {label}")
        samples.append(dict(row, case="registry", mode=label, trial="profile"))


def diagnostics(root):
    """Use two bad definitions and ensure the first error is stable across worker counts."""
    cases = [("pack", "x * n", "root0000", range(300)),
             ("single", "false", "E0308", (257,)),
             ("multiple", "false", "E0308", (0, 257))]
    for kind, body, marker, bad in cases:
        source = root / f"bad_{kind}.rs"
        source.write_text("#![no_std]\n" + "\n".join(
            f'#[no_mangle] pub extern "C" fn root{i:04}(x:u64,n:u64)->u64 {{ '
            + (body if i in bad else "x+n") + " }" for i in range(300)))
        expected = None
        for compiler in ([batch.RUSTC] if kind == "pack" else [control.RUSTC, batch.RUSTC]):
            role = "stock" if compiler == control.RUSTC else "fork"
            for i, jobs in enumerate(("1", "2", "4", "8", "2", "4", "8")):
                env = dict(os.environ)
                flags = list(linked.FLAGS)
                if kind != "pack":
                    flags.append("--error-format=json")
                if role == "stock":
                    flags.extend(["-Zunstable-options", "--jobs-frontend=" + jobs])
                else:
                    env.update(RUSTC_GPU_FRONTEND=jobs, RUSTC_GPU_BACKEND=str(batch.FRESH))
                    if jobs != "1":
                        env.update(GROUPED if i > 3 else AUTO, RUSTC_GPU_RANK="1")
                result = subprocess.run([compiler, *flags, source, "-o", root / "bad.o"],
                                        capture_output=True, env=env, timeout=30)
                (root / f"{kind}-{role}-{jobs}-{i}.diagnostic").write_bytes(result.stderr)
                if result.returncode != 1 or marker.encode() not in result.stderr:
                    raise RuntimeError(f"Unexpected {kind} failure: {result.stderr!r}")
                # Stock parallel rustc reorders independent errors. Require all
                # JSON diagnostic records including spans byte-for-byte.
                records = result.stderr.splitlines()
                if kind == "multiple":
                    if sum(json.loads(line).get("code") is not None for line in records) != 2:
                        raise RuntimeError("Expected two independent diagnostics")
                    records.sort()
                if expected is not None and expected != records:
                    raise RuntimeError(f"Unstable {kind} diagnostics: {result.stderr!r}")
                expected = records


def large(root, rng, samples, stats):
    names = [f"root{i:04}" for i in range(4096)]
    source = scale.fixture(root, names)
    scale.driver(root, names, os.environ)
    modes = {"serial": FOUR, "auto": dict(FOUR, **AUTO), "grouped": dict(FOUR, **GROUPED)}
    with batch.worker(root, "service", 1, 0, stats) as server:
        env = dict(server, RUSTC_GPU_BACKEND=str(batch.CLIENT))
        request = root / "capture"
        request.write_text('#!/bin/sh\ntee "$RAW" | "$CLIENT"\n')
        request.chmod(0o700)
        reference = None
        for label, flags in {"one": dict(RUSTC_GPU_FRONTEND="1"), **modes,
                             "eight": dict(RUSTC_GPU_FRONTEND="8", **GROUPED, RUSTC_GPU_RANK="1")}.items():
            obj = root / f"{label}.o"
            raw = obj.with_suffix(".mir")
            config = dict(env, RUSTC_GPU_BACKEND=str(request), RAW=str(raw),
                          CLIENT=str(batch.CLIENT), **flags)
            linked.timed([batch.RUSTC, *linked.FLAGS, source, "-o", obj], config, obj.with_suffix(".stderr"))
            digests = dict(request=batch.digest(raw), object=batch.digest(obj), size=raw.stat().st_size)
            if reference is not None and reference != digests:
                raise RuntimeError(f"Serial/parallel byte mismatch in {label}")
            reference = digests
            scale.link(obj, env)
            scale.verify(obj, names, env)
        stats["large"] = reference
        for trace in (None, "span", "full"):
            for i, sequence in enumerate(balanced(modes, rng, 5)):
                for mode in sequence:
                    obj = root / f"{mode}-{trace}-{i}.o"
                    log = obj.with_suffix(".stderr")
                    config = dict(env, **modes[mode])
                    if trace:
                        config.update(RUSTC_GPU_PREP_TRACE=trace)
                    row = linked.timed([batch.RUSTC, *linked.FLAGS, source, "-o", obj], config, log)
                    if batch.digest(obj) != reference["object"]:
                        raise RuntimeError(f"Object changed in {obj}")
                    row["stages"] = stages(log, config)
                    if trace:
                        pack, = [s for s in row["stages"] if s["phase"] == "pack"]
                        if pack["bytes"] != reference["size"]:
                            raise RuntimeError(f"Pack size not verified in {obj}")
                        if trace == "full" and mode != "serial" and pack["peak"] < 2:
                            raise RuntimeError(f"No concurrent pack callbacks in {obj}")
                        if trace == "span" and (pack["peak"] or pack["work_ns"]):
                            raise RuntimeError(f"Unexpected callback timing in {obj}")
                        row["pack_ms"] = pack["span_ns"] / 1e6
                    samples.append(dict(row, case="large", mode=mode, trial=i, profile=trace))
    for mode in modes:
        rows = [s for s in samples if s["case"] == "large" and s["mode"] == mode and s["trial"]]
        print(mode, "compile ms", median(s["wall_ms"] for s in rows if not s["profile"]),
              "profile pack ms", {t: median(s["pack_ms"] for s in rows if s["profile"] == t)
                                  for t in ("full", "span")}, flush=True)


def main():
    batch.clear_worker_settings()
    root = Path(tempfile.mkdtemp(prefix="parallel-prep-", dir=batch.RUNS))
    print(root, flush=True)
    identity = batch.manifest()
    identity.update(cargo_home=str(baseline.check_cargo_config(root)), jobs=corpus.JOBS,
                    flat=batch.digest(real_rust.CPU), state=baseline.snapshot())
    (root / "manifest.json").write_text(json.dumps(identity, indent=2))
    rng = random.Random(batch.SEED)
    controls = {k: dict(v, RUSTC=str(batch.RUSTC))
                for k, v in (("fork", {}), ("adaptive", POLICY), ("ranked", RANK))}
    controls["fixed8"] = dict(RUSTC=str(batch.RUSTC), RUSTC_GPU_FRONTEND="8")
    controls["stock"] = dict(RUSTC=str(control.RUSTC))
    samples = []
    stats = dict(controls=controls, samples=samples, seed=batch.SEED)
    try:
        diagnostics(root)
        registry(root, samples)
        large(root, rng, samples, stats)
        for case in ("generic", "derive-json"):
            cargo(root, case, controls, rng, samples)
        stats["complete"] = True
    finally:
        (root / "results.json").write_text(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
