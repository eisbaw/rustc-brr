"""One physical launch per observation. Trusted generated inputs only."""

from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "runs/resident-concurrency"
GUEST = ROOT / "runs/resident-rustc"
LIB = Path("lib/rustlib/aarch64-unknown-linux-gnu/lib")
CONTROL = ROOT / "runs/control/rust/build/host/stage1"
MAX_COMPILERS = 128
FUEL = 10000000000


def require(ok, text):
    if not ok:
        raise RuntimeError(text)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_results(got, expected):
    require(got == expected, "different output or wrong order")
    require(len(set(got)) == len(got), "non-unique output")


def timeline(stdout, n, period, failed=None):
    starts, ends, marks = [], [], []
    sms = set()
    pages, steps = [], []
    for i, line in enumerate(stdout.splitlines()):
        fields = line.split()
        guest, trap, status, count, size = map(int, fields[:5])
        require(
            guest == i and count > 0 and bool(status or trap) == (failed == i),
            fields[:5],
        )
        times = []
        pages.append(size)
        steps.append(count)
        for event in fields[5:]:
            ns, sm = map(int, event.split(":"))
            require(ns and (not times or ns > times[-1]), "non-monotonic progress")
            times.append(ns)
            sms.add(sm)
        require(len(times) == 2 + min(128, count // period), "missing samples")
        starts.append(times[0])
        ends.append(times[-1])
        marks.append(times[1:-1])
    require(len(starts) == n, "missing guests")
    first, last = max(starts), min(ends)
    middle = (first + last) // 2
    advancing = sum(
        any(first < t <= middle for t in m) and any(middle < t < last for t in m)
        for m in marks
    )
    events = [(t, 1) for t in starts] + [(t, -1) for t in ends]
    peak = live = 0
    for _, delta in sorted(events):
        live += delta
        peak = max(live, peak)
    return dict(
        peak=peak,
        common_ms=max(0, last - first) / 1e6,
        advancing=advancing,
        observed_sms=len(sms),
        max_pages=max(pages),
        min_steps=min(steps),
        max_steps=max(steps),
    )


def verify_progress(stats, n, serial):
    if serial:
        require(
            stats["peak"] == 1 and not stats["common_ms"], "unexpected serial overlap"
        )
    else:
        require(stats["advancing"] == n, "no common progress")


def mutations():
    # The intervals overlap, but all samples of the first program precede the second.
    stale = "0 0 0 2 0 10:0 20:0 30:0 100:0\n1 0 0 2 0 40:1 50:1 80:1 110:1"
    for test, error in [
        (lambda: verify_results([20, 10], [10, 20]), "different output or wrong order"),
        (
            lambda: verify_progress(timeline(stale, 2, 1), 2, False),
            "no common progress",
        ),
    ]:
        try:
            test()
        except RuntimeError as exc:
            require(str(exc) == error, exc)
            print("rejected", error, flush=True)
        else:
            raise RuntimeError("mutation escaped")


def references(root):
    # Copy the sysroot once and hardlink only these disposable copies into WASI roots.
    shared = root / "sys" / LIB
    shared.mkdir(parents=True)
    for path in (CONTROL / LIB).glob("*.rmeta"):
        shutil.copyfile(path, shared / path.name)
    refs = []
    for i in range(MAX_COMPILERS):
        source = root / f"{i}.rs"
        source.write_text(f"#![no_std]\npub const TOKEN: u32 = {10000+i};\n")
        folder = root / f"reference-{i}"
        shutil.copytree(root / "sys", folder / "sys", copy_function=os.link)
        os.link(source, folder / "test.rs")
        refs.append(folder)
    reference = ROOT / "candidates/resident-rustc/reference.py"
    subprocess.run(
        ["/usr/bin/python3", reference, *refs],
        cwd=GUEST,
        env={**os.environ, "PYTHONPATH": str(GUEST / "engine")},
        check=True,
    )
    hashes = [sha(r / "result.rmeta") for r in refs]
    require(len(set(hashes)) == MAX_COMPILERS, "references not distinct")
    return hashes


def tiny_programs(folder, n):
    import wasmtime as w

    engine = w.Engine()
    expected = []
    folder.mkdir()
    module_ids = set()
    for i in range(n):
        seed = 2 * i + 1
        # The immediate and opcode vary. Global writes are private to each instance.
        op = "add" if i % 2 == 0 else "sub"
        binary = w.wat2wasm(
            f"""(module
            (global $sum (mut i32) (i32.const 0))
            (func (export "_start") (local $i i32)
              i32.const 8192 local.set $i
              (loop $loop
                global.get $sum i32.const {seed} i32.{op} global.set $sum
                local.get $i i32.const 1 i32.sub local.tee $i br_if $loop)))"""
        )
        w.Module.validate(engine, binary)
        (folder / f"{i}.wasm").write_bytes(binary)
        module_ids.add(hashlib.sha256(binary).hexdigest())
        expected.append((seed * (8192 if op == "add" else -8192)) % 2**32)
    require(len(module_ids) == n, "duplicate tiny module")
    return expected


def measure(root, mode, n, width, inputs, refs, failed=None, over=False):
    name = f"{mode}-{n}-{width}" + ("-failure" if failed is not None else "")
    target = root / name
    cmd = list(map(str, [BASE / "probe", mode, n, width, FUEL, inputs, target]))
    start = time.monotonic_ns()
    run = subprocess.run(cmd, text=True, capture_output=True)
    wall = (time.monotonic_ns() - start) / 1e6
    trace = root / f"{name}.trace"
    trace.write_text(run.stdout)
    (root / f"{name}.stderr").write_text(run.stderr)
    record = dict(
        name=name,
        cmd=cmd,
        status=run.returncode,
        wall_ms=round(wall, 3),
        trace=sha(trace),
    )
    with (root / "commands.jsonl").open("a") as out:
        print(json.dumps(record), file=out)
    if run.returncode == 77 and n > 64 and mode == "rustc":
        print(name, "SKIP", run.stderr, flush=True)
        return
    require(
        run.returncode == int(failed is not None), (name, run.returncode, run.stderr)
    )
    metrics = {
        k: float(v) if "." in v else int(v)
        for k, v in re.findall(r"(\w+)=([\d.]+)", run.stderr)
    }
    stats = timeline(run.stdout, n, metrics["period"], failed)
    if mode == "rustc":
        outputs = []
        for i in range(n):
            artifact = target / f"{i}.rmeta"
            if i == failed:
                require("E0308" in run.stderr and not artifact.exists(), "bad neighbor")
            else:
                outputs.append(sha(artifact))
    else:
        outputs = list(map(int, (target / "results").read_text().splitlines()))
    verify_results(outputs, [refs[i] for i in range(n) if i != failed])
    ceiling = metrics["sms"] * metrics["blocks_per_sm"] * metrics["width"]
    sample = dict(
        **record,
        **metrics,
        **stats,
        occupancy_limit=ceiling,
        per_second=round(1000 * n / metrics["device_ms"], 3),
    )
    with (root / "samples.jsonl").open("a") as out:
        print(json.dumps(sample), file=out)
    print(
        name,
        {
            k: v
            for k, v in sample.items()
            if k
            in (
                "device_ms",
                "wall_ms",
                "per_second",
                "peak",
                "advancing",
                "common_ms",
                "observed_sms",
                "occupancy_limit",
                "allocated",
                "max_steps",
                "max_pages",
            )
        },
        flush=True,
    )
    if not over and failed is None:
        verify_progress(stats, n, width == "serial")
    return ceiling


def safety(root, tiny):
    for tool in ("memcheck", "racecheck", "synccheck"):
        for mode, inputs, width in [("rustc", root, 1), ("tiny", tiny, 32)]:
            out = root / f"{tool}-{mode}"
            result = subprocess.run(
                [
                    "compute-sanitizer",
                    "--tool",
                    tool,
                    "--error-exitcode",
                    "99",
                    BASE / "probe",
                    mode,
                    "2",
                    str(width),
                    "5000",
                    inputs,
                    out,
                ],
                text=True,
                capture_output=True,
                env={**os.environ, "PATH": "/usr/local/cuda/bin:/usr/bin:/bin"},
            )
            log = result.stderr + result.stdout
            (root / f"{tool}-{mode}.log").write_text(log)
            print(tool, mode, result.returncode, flush=True)
            success = (
                "RACECHECK SUMMARY: 0 hazards"
                if tool == "racecheck"
                else "ERROR SUMMARY: 0 errors"
            )
            require(
                result.returncode == 1
                and success in log
                and out.is_dir()
                and not list(out.iterdir())
                and len(re.findall(r"^\d+ 6 \d+ 5001 ", log, re.M)) == 2,
                log,
            )


def main():
    mutations()
    root = Path(tempfile.mkdtemp(prefix="trial-", dir=BASE))
    print(root, flush=True)
    compiler = GUEST / "resident.wasm"
    probe = BASE / "probe"
    require(
        probe.read_bytes().count(compiler.read_bytes()) == 1, "wrong embedded guest"
    )
    print("compiler", sha(compiler), "probe", sha(probe), flush=True)
    identity = json.loads(
        subprocess.check_output(
            ["python3", ROOT / "tools/control.py", "preflight"], cwd=ROOT
        )
    )
    identity.update(compiler=sha(compiler), probe=sha(probe))
    (root / "identity.json").write_text(json.dumps(identity, indent=2))
    hashes = references(root)
    for n in (1, 2, 4, 8, 16, 32, 48, 64, 96, 112, 128):
        measure(root, "rustc", n, 1, root, hashes)
    measure(root, "rustc", 2, "serial", root, hashes)
    mixed = root / "mixed"
    shutil.copytree(root / "sys", mixed / "sys", copy_function=os.link)
    for i in range(3):
        if i == 1:
            (mixed / "1.rs").write_text("#![no_std]\npub const TOKEN: u32 = true;\n")
        else:
            os.link(root / f"{i}.rs", mixed / f"{i}.rs")
    measure(root, "rustc", 3, 1, mixed, hashes, failed=1)
    tiny = root / "tiny"
    refs = tiny_programs(tiny, 65536)
    measure(root, "tiny", 2, "serial", tiny, refs)
    for width in (1, 32, 128):
        cap = measure(root, "tiny", 512, width, tiny, refs)
        limit = min(cap, len(refs))
        if limit != 512:
            measure(root, "tiny", limit, width, tiny, refs)
        if limit < len(refs):
            measure(
                root, "tiny", min(limit * 2, len(refs)), width, tiny, refs, over=True
            )
    safety(root, tiny)
    print("samples", sha(root / "samples.jsonl"), flush=True)


if __name__ == "__main__":
    main()
