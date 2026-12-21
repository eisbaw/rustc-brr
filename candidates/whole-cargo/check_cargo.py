"""One direct worker process per dependency. No capture or instrumentation in trials."""
import json
from pathlib import Path
import random
import shutil
import statistics
import subprocess
import sys
import tempfile

import graph
from graph import PACKAGE, SELECTED, baseline, check, corpus, require
import profile_cargo


def capture(directory, stale=False):
    """Exclusive on-disk input and output witnesses for each actual invocation."""
    path = directory / "recorder"
    path.write_text(f"""#!{sys.executable}
import sys, subprocess
from pathlib import Path
root = Path(__file__).parent
data = sys.stdin.buffer.read()
name = {{b"GPU6":"unicode_xid", b"GPU7":"rustc_lexer"}}[data[:4]]
folder = root / name
folder.mkdir()
(folder/"request").write_bytes(data)
if {stale} and name == "rustc_lexer":
    reply = (root/"unicode_xid/reply").read_bytes()
else:
    reply = subprocess.check_output([{str(check.WORKER)!r}], input=data)
(folder/"reply").write_bytes(reply)
sys.stdout.buffer.write(reply)
""")
    path.chmod(0o700)
    return path


def rejected(root):
    reasons = {}
    for case, reason in [
        ("duplicate", "duplicate RUSTC_GPU_WHOLE"),
        ("empty", "invalid or duplicate RUSTC_GPU_WHOLE"),
        ("missing-wide", "wide MIR requires"),
        ("dev", "no overflow checks, debug info, incremental"),
        ("stale", "wrong whole crate response"),
    ]:
        folder = root / case
        work, target = graph.workspace(folder)
        env = graph.env(target, "gpu", capture(folder, stale=True))
        if case == "duplicate":
            env["RUSTC_GPU_WHOLE"] += ",unicode_xid"
        if case == "empty":
            env["RUSTC_GPU_WHOLE"] += ","
        if case == "missing-wide":
            env["RUSTC_GPU_WIDE"] = "absent"
        cmd = corpus.build_command(PACKAGE, "dev" if case == "dev" else "release")
        result = subprocess.run(cmd, env=env, cwd=work, capture_output=True, timeout=90)
        (folder / "failure.log").write_bytes(result.stdout + result.stderr)
        require(result.returncode == 101 and reason.encode() in result.stdout + result.stderr,
                f"unexpected rejection in {folder}")
        require(not list(target.rglob("librustc_lexer*.rlib"))
                and not list(target.rglob("rustc_lexer*.resident_gpu.rcgu.o")), folder)
        if case == "stale":
            (one, two) = [folder / n for n in SELECTED]
            require((one / "request").read_bytes() != (two / "request").read_bytes()
                    and (one / "reply").read_bytes() == (two / "reply").read_bytes(), case)
            graph.receipts(result.stderr.decode(), SELECTED[:1])
        else:
            require(not any((folder / n).exists() for n in SELECTED), case)
        reasons[case] = [result.returncode, reason]
    return reasons


def activation(root):
    record = root / "capture"
    work, target = graph.workspace(record)
    worker = capture(record)
    clean = graph.build(record / "clean", work, target, "gpu", backend=worker,
                        reference=record, probes=record)
    # Cargo replays stderr on cache hits. The recorder cannot be invoked twice.
    noop = graph.build(record / "noop", work, target, "gpu", backend=worker,
                       rebuilt=set(), reference=record)
    require(clean["libraries"]["unicode_xid"]["receipt"] ==
            noop["libraries"]["unicode_xid"]["receipt"], "unexpected fresh request")
    matched = graph.build(record / "matched", work, target, "llvm", probes=record / "matched")
    again = graph.build(record / "again", work, target, "gpu", reference=record)
    for name in SELECTED:
        require(clean["libraries"][name]["receipt"]["pid"] !=
                again["libraries"][name]["receipt"]["pid"], "replayed receipt")

    # A successful mixed build must still fail the complete-coverage check.
    partial = root / "partial"
    work, target = graph.workspace(partial)
    env = graph.env(target, "gpu")
    env.pop("RUSTC_GPU_WIDE")
    env["RUSTC_GPU_WHOLE"] = SELECTED[0]
    baseline.invoke(corpus.build_command(PACKAGE, "release"), work, env, partial / "cargo")
    graph.outputs(target / "release" / PACKAGE)
    text = (partial / "cargo.stderr").read_text()
    graph.receipts(text, SELECTED[:1])
    try:
        graph.inspect(partial / "cargo", target, "gpu")
    except RuntimeError as err:
        require("wrong dispatches" in str(err), err)
    else:
        raise RuntimeError("missed second dispatch was accepted")
    return dict(clean=clean, noop=noop, matched=matched, again=again,
                missed_second_dispatch_detected=True)


def invalidation(root):
    """Reuse the target, backend path and sources. Replayed stderr is not proof of dispatch."""
    folder = root / "invalidation"
    work, target = graph.workspace(folder)
    worker = shutil.copy2(check.WORKER, folder / "worker")
    env = graph.env(target, "gpu", worker)
    cmd = corpus.build_command(PACKAGE, "release")
    rows = {}
    for case in ("prime", "stack", "restore"):
        log = folder / case
        settings = dict(env, GPU_STACK_ONLY="1") if case == "stack" else env
        baseline.invoke(cmd, work, settings, log)
        rebuilt = graph.UNITS if case == "prime" else {*SELECTED, PACKAGE}
        rows[case] = graph.inspect(log, target, "gpu", rebuilt=rebuilt)
    for name in SELECTED:
        a, b, c = [row["libraries"][name] for row in rows.values()]
        require(a["object"] != b["object"] and a["object"] == c["object"] and
                a["receipt"]["request"] == b["receipt"]["request"] == c["receipt"]["request"],
                f"stale {name} after stack toggle")
    worker.write_text(f"#!{sys.executable}\nimport sys\nsys.stdin.buffer.read()\nsys.exit(1)\n")
    result = subprocess.run(cmd, env=env, cwd=work, capture_output=True, timeout=90)
    (folder / "replacement.log").write_bytes(result.stdout + result.stderr)
    require(result.returncode == 101 and b"whole backend failed" in result.stdout + result.stderr,
            "stale successful build after same-path worker replacement")
    return rows


def edits(root):
    results = {}
    for case, rebuilt in [("leaf", {PACKAGE}), ("public", {PACKAGE, "bench_input"})]:
        folder = root / case
        work, target = graph.workspace(folder)
        prime = graph.build(folder / "prime", work, target, "gpu", reference=root / "capture")
        delta = corpus.edit(work, PACKAGE, case)
        edited = graph.build(folder / "edit", work, target, "gpu", reference=root / "capture",
                             rebuilt=rebuilt, delta=delta)
        clean = graph.build(folder / "independent", work, folder / "reference", "gpu",
                            reference=root / "capture", delta=delta)
        require(prime["binary"] != edited["binary"] == clean["binary"], case)
        results[case] = dict(prime=prime, edited=edited, clean=clean)
    return results


def costs(root):
    modes = ["stock", "disabled", "llvm", "gpu"]
    rng = random.Random(520023)
    rows = []
    for i in range(4):
        rng.shuffle(modes)
        for mode in modes:
            record = root / f"{i}-{mode}"
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                work, target = graph.workspace(Path(tmp) / "trial")
                row = graph.build(record, work, target, mode,
                                  reference=root / "capture" if mode == "gpu" else None)
                rows.append(dict(mode=mode, round=i, warmup=i == 0, **row))
    return dict(rows=rows, median_ms={
        mode: statistics.median(r["wall_ns"] for r in rows if r["mode"] == mode and r["round"])/1e6
        for mode in modes})


def main():
    root = check.begin("whole-cargo-")
    check.unicode_source("rustc_lexer", "0.1.0")
    check.unicode_source("unicode-xid", "0.2.6")
    inputs = dict(cargo_home=str(baseline.check_cargo_config(root)), jobs=corpus.JOBS,
                  rustflags="", snapshot=baseline.snapshot(), settings=graph.settings("gpu"))
    results = {"inputs": inputs}
    for run in (activation, rejected, invalidation, edits, costs, profile_cargo.trace):
        print(run.__name__, flush=True)
        results[run.__name__] = run(root)
        (root / "results.json").write_text(json.dumps(results, indent=2))
    print(root / "results.json")


if __name__ == "__main__":
    main()
