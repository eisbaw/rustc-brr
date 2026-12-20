"""Checked release builds of the independent registry predicate workload on GX10."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import baseline
import control
import corpus
from linked import batch
from compare import CPU

SOURCE = control.ROOT / "candidates/real-rust"
LEAVES = {"regex_syntax": ["is_meta_character", "is_escapeable_character", "is_word_byte"],
          "rustc_lexer": ["is_whitespace"]}
SELECTOR = ",".join(f"{crate}::{name}" for crate in LEAVES for name in LEAVES[crate])
UNITS = {*LEAVES, "unicode_xid", "classify"}
COMMAND = corpus.build_command("classify", "release")


def environment(worker=None, compiler=batch.RUSTC, selector=SELECTOR):
    """Return overrides for trial(). Use worker='llvm' for matching no-inline attributes."""
    env = dict(RUSTC=str(compiler))
    if worker:
        env.update(RUSTC_GPU_RLIB=selector, RUSTC_GPU_BACKEND=str(worker))
    return env


def verify(record, target, gpu, reference=None, *, inline_control=False, edited=False):
    """Check mixed archives and native result outside Cargo timings. Keep objects for replay."""
    binary = target / "release/classify"
    corpus.check_output(binary, ["a^ >_9雪"], "2 1 3 3" if edited else "1 1 3 3")
    subprocess.run([binary, "--check"], check=True, timeout=30)
    executable = control.output("nm", "--defined-only", binary).splitlines()
    result = {}
    for crate, leaves in LEAVES.items():
        rlib, = (target / "release/deps").glob(f"lib{crate}-*.rlib")
        listing = control.output("ar", "t", rlib).splitlines()
        members = [m for m in listing if m.endswith(".resident_gpu.rcgu.o")]
        if len(members) != int(gpu) or not {"lib.rmeta", "lib.rmeta-link"} <= set(listing):
            raise RuntimeError(f"Wrong GPU or metadata members in {rlib}: {listing}")
        cpu = [m for m in listing if m.endswith(".o") and m not in members]
        if not cpu:
            raise RuntimeError(f"Expected mixed LLVM objects in {rlib}")
        row = result[crate] = dict(cpu_objects=len(cpu), rlib_bytes=rlib.stat().st_size)
        if not gpu and not inline_control:
            continue
        symbols = control.output("readelf", "-Ws", rlib)
        names = re.findall(r"FUNC\s+GLOBAL\s+DEFAULT\s+\d+\s+(\S+)", symbols)
        row["exports"] = {}
        for leaf in leaves:
            name, = [name for name in names if name.endswith(leaf)]
            if sum(line.endswith(f" T {name}") for line in executable) != 1:
                raise RuntimeError(f"Missing or duplicated {name} in linked app")
            row["exports"][leaf] = name
        if not gpu:
            continue
        data = subprocess.check_output(["ar", "p", rlib, members[0]])
        dest = record / crate
        dest.mkdir(exist_ok=True)
        obj = dest / "worker.o"
        if obj.exists():
            if data != obj.read_bytes():
                raise RuntimeError(f"Wrong captured response in {rlib}")
            dispatch = json.loads((dest / "time.json").read_text())
            request = dest / "request"
            row.update(dispatch=dispatch, request_bytes=request.stat().st_size,
                       request_sha256=batch.digest(request))
        elif reference is None:
            raise RuntimeError(f"No independent reference object for {crate}")
        else:
            obj.write_bytes(data)
        if reference and data != (reference / crate / "worker.o").read_bytes():
            raise RuntimeError(f"Worker differs from reference for {crate}")
        exports = control.output("nm", "-g", "--defined-only", obj).splitlines()
        if sorted(line.split()[-1] for line in exports) != sorted(row["exports"].values()):
            raise RuntimeError(f"Unexpected object exports in {obj}: {exports}")
        row.update(sha256=batch.digest(obj), bytes=len(data))
        if crate == "regex_syntax":
            calls = control.output("readelf", "-Wr", obj)
            if not any("R_AARCH64_CALL26" in line and row["exports"]["is_meta_character"] in line
                       for line in calls.splitlines()):
                raise RuntimeError(f"Missing selected call in {obj}")
    return result


def build(record, work, env, rebuilt):
    record.mkdir()
    stats = baseline.invoke(COMMAND, work, env, record / "cargo")
    events = map(json.loads, (record / "cargo.jsonl").read_text().splitlines())
    units = [m for m in events if m["reason"] == "compiler-artifact"]
    names = [u["target"]["name"] for u in units]
    actual = [u["target"]["name"] for u in units if not u["fresh"]]
    if sorted(names) != sorted(UNITS) or sorted(actual) != sorted(rebuilt):
        raise RuntimeError(f"Unexpected units {names} or rebuilds {actual} in {record}")
    return dict(stats, rebuilt=actual)


def trial(root, label, env, reference=None, *, capture=False, edited=False):
    """Measure a fresh release build with caller-supplied compiler and worker overrides."""
    record = root / label
    backend = env.get("RUSTC_GPU_BACKEND")
    gpu = backend not in (None, "llvm")
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        target = Path(tmp) / "target"
        work = shutil.copytree(SOURCE, Path(tmp) / "workspace", ignore=shutil.ignore_patterns("target"))
        settings = corpus.build_env(target)
        for key in ("RUSTC_GPU_BACKEND", "RUSTC_GPU_RLIB"):
            settings.pop(key, None)
        settings.update(env)
        if capture:
            settings.update(RUSTC_GPU_BACKEND=str(SOURCE / "capture.py"),
                            CAPTURE_DIR=str(record), CAPTURE_WORKER=backend)
        stats = build(record, work, settings, UNITS)
        if capture and {p.name for p in record.iterdir() if p.is_dir()} != LEAVES.keys():
            raise RuntimeError(f"Unexpected dispatches in {record}")
        stats["members"] = verify(record, target, gpu, reference, inline_control=backend == "llvm")
        if capture:
            for crate in LEAVES:
                if backend == str(batch.FRESH) and b"GPU upload=" not in (record / crate / "stderr").read_bytes():
                    raise RuntimeError(f"No CUDA dispatch for {crate}")
                info, = (target / "release/deps").glob(f"{crate}-*.d")
                deps = info.read_text().splitlines()
                for key in ("RUSTC_GPU_BACKEND", "RUSTC_GPU_RLIB"):
                    if f"# env-dep:{key}={settings[key]}" not in deps:
                        raise RuntimeError(f"Missing {key} in {info}")
                if not any(line.endswith(" " + settings["RUSTC_GPU_BACKEND"]) for line in deps):
                    raise RuntimeError(f"Missing worker file dependency in {info}")
        if edited:
            # Keep the wrapper path unchanged. An unexpected resubmission fails the capture.
            stats["noop"] = build(record / "noop", work, settings, [])
            main = work / "src/main.rs"
            main.write_text(main.read_text().replace("let spaces = ", "let spaces = 1 + "))
            stats["edit"] = build(record / "edit", work, settings, ["classify"])
            verify(record / "edit", target, gpu, record, edited=True)
            clean = Path(tmp) / "clean"
            clean_env = dict(settings, CARGO_TARGET_DIR=str(clean), RUSTC_GPU_BACKEND=backend)
            stats["clean"] = build(record / "clean", work, clean_env, UNITS)
            verify(record / "clean", clean, gpu, record, edited=True)
            if batch.digest(target / "release/classify") != batch.digest(clean / "release/classify"):
                raise RuntimeError("Edited consumer differs from its clean build")
    return stats


def high_bits(record, members):
    macros = {"WORD": "is_word_byte", "META": "is_meta_character",
              "SPACE": "is_whitespace", "ESCAPE": "is_escapeable_character"}
    names = {name: symbol for row in members.values() for name, symbol in row["exports"].items()}
    args = [f'-D{key}="{names[name]}"' for key, name in macros.items()]
    objects = [record / crate / "worker.o" for crate in LEAVES]
    binary = record / "abi"
    subprocess.run(["cc", "-O2", SOURCE / "abi.c", *args, *objects, "-o", binary], check=True)
    subprocess.run([binary], check=True)


def comparison_tests(root, backend):
    selector = ",".join("compare::" + name for name in ("eq", "ne", "ge", "classify"))
    for level in ("0", "3"):
        dest = root / ("compare" + level)
        dest.mkdir()
        lib = dest / "libcompare.rlib"
        env = dict(os.environ, **environment(backend, selector=selector))
        subprocess.run([batch.RUSTC, SOURCE / "compare.rs", "--crate-type=rlib",
                        "-Coverflow-checks=no", "-Copt-level=" + level, "-o", lib],
                       env=env, check=True)
        if "resident_gpu" not in control.output("ar", "t", lib):
            raise RuntimeError(f"Missing comparison object in {lib}")
        binary = dest / "check"
        subprocess.run([batch.RUSTC, SOURCE / "check_compare.rs", "--extern", f"compare={lib}",
                        "-o", binary], check=True)
        subprocess.run([binary], check=True)


def negatives(root, reference):
    dest = root / "negative"
    dest.mkdir()
    bad = dest / "bad.rs"
    bad.write_text("pub fn test(x: u8) -> bool { x + 1 == 0 }\n")
    wrong = dest / "swap"
    wrong.write_text(f'#!/bin/sh\ncat >/dev/null\ncat "{reference}/rustc_lexer/worker.o"\n')
    wrong.chmod(0o700)
    for selector, error in (("bad::test", "Add on u8"), ("bad::missing", "no root function"),
                            ("bad::test,bad::test", "duplicate GPU selector"),
                            ("bad::test,bad::more::oops", "invalid GPU selector"),
                            ("bad::test,bad", "expected RUSTC_GPU_RLIB"),
                            ("bad::swap", "worker export 0 does not match request")):
        swap = selector == "bad::swap"
        if swap:
            bad.write_text("pub fn swap(x: u8) -> bool { x == 0 }\n")
        env = environment(wrong if swap else CPU, selector=selector)
        run = subprocess.run([batch.RUSTC, "--crate-type=rlib", "-O", bad, "--out-dir", dest],
                             env=dict(os.environ, **env), capture_output=True, timeout=30)
        if run.returncode != 1 or error not in run.stderr.decode() or (dest / "libbad.rlib").exists():
            raise RuntimeError(f"{selector}: expected {error}, got {run}")


def main():
    batch.clear_worker_settings()
    root = Path(tempfile.mkdtemp(prefix="real-rust-", dir=batch.RUNS))
    print(root, flush=True)
    manifest = batch.manifest()
    manifest.update(selector=SELECTOR, jobs=corpus.JOBS, source=control.tree_digest(SOURCE, ["."]),
                    flat=batch.digest(CPU), cargo_home=str(baseline.check_cargo_config(root)))
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2))
    results = {}
    for mode, compiler, worker in [("llvm", control.RUSTC, None), ("fork", batch.RUSTC, None),
                                   ("noinline", batch.RUSTC, "llvm")]:
        results[mode] = trial(root, mode, environment(worker, compiler))
        print(mode, results[mode]["wall_ns"], flush=True)
    flat = dict(environment(CPU), FLAT_THREADS="1")
    reference = root / "flat"
    with batch.worker(root, "service", 1, 0, results) as service:
        warm = dict(environment(batch.CLIENT), GPU_BATCH_SOCKET=service["GPU_BATCH_SOCKET"])
        reverse = ",".join(reversed(SELECTOR.split(",")))
        for mode, env in [("flat", flat), ("cold", environment(batch.FRESH)),
                          ("warm", warm), ("reversed", dict(flat, RUSTC_GPU_RLIB=reverse))]:
            stats = results[mode] = trial(root, mode, env, None if mode == "flat" else reference,
                                          capture=True, edited=mode == "cold")
            high_bits(root / mode, stats["members"])
            for crate, row in stats["members"].items():
                if row["request_sha256"] != results["flat"]["members"][crate]["request_sha256"]:
                    raise RuntimeError(f"{mode}: packed request differs for {crate}")
                if row["exports"] != results["noinline"]["members"][crate]["exports"]:
                    raise RuntimeError(f"{mode}: LLVM symbol mismatch for {crate}")
            print(mode, stats["wall_ns"], flush=True)
    rows = (root / "service.log").read_text().splitlines()[1:]
    if len(rows) != len(LEAVES) or any(row.split()[-1] != "1" for row in rows):
        raise RuntimeError(f"Expected one service response per selected crate, got {rows}")
    comparison_tests(root, batch.FRESH)
    negatives(root, reference)
    (root / "results.json").write_text(json.dumps(results, indent=2))
    print("Registry predicates, both archives, edited builds, ABI and rejection checks passed")


if __name__ == "__main__":
    main()
