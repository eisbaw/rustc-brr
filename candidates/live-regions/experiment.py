"""Fresh GX10 workspace builds. Only for the frozen trusted local workspace."""

from collections import Counter
import contextlib
import hashlib
import json
import os
from pathlib import Path
import select
import shutil
import statistics
import subprocess
import tempfile
import time
import threading
import signal

from build import BASE, HERE, build, control, environment
import baseline
import corpus

POOL = {5, 6, 7, 8, 15, 16, 17, 18}
MODES = ("stock", "gpu", "cpu", "gpu-scc")
CORE = {
    "rustc_lexer": (73, 3090),
    "serde_core": (2335, 47780),
    "itertools": (1294, 26009),
}
FIELDS = "solves cpu gpu audited regions groups total_ns wait_ns peak largest".split()
COMMAND = [
    "cargo",
    "build",
    "--workspace",
    "--release",
    "--frozen",
    "--jobs",
    "8",
    "--message-format=json-render-diagnostics",
]
clock = time.monotonic_ns


def check(ok, details):
    if not ok:
        raise ValueError(details)


def save(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


@contextlib.contextmanager
def grid(worker, folder, mode):
    state = dict(groups=0, startup_ns=0)
    if mode in ("stock", "cpu"):
        yield state
        return
    q = folder / "queue"
    env = dict(os.environ, LIVE_QUEUE=str(q), LD_LIBRARY_PATH="")
    started = clock()
    with (folder / "server.err").open("xb") as err:
        proc = subprocess.Popen(
            [worker / "server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=err,
            env=env,
        )
        try:
            check(
                select.select([proc.stdout], [], [], 30)[0]
                and proc.stdout.readline() == b"ready\n",
                folder,
            )
            state["startup_ns"] = clock() - started
            yield state
            reply, _ = proc.communicate(b"q", timeout=30)
            (folder / "completion.txt").write_bytes(reply)
            check(
                proc.returncode == 0 and reply == f"done {state['groups']}\n".encode(),
                (reply, state),
            )
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            q.unlink(missing_ok=True)


def options(worker, folder, mode):
    env = environment(worker)
    if mode != "stock":
        env.update(
            LIVE_MODE=mode, LIVE_QUEUE=str(folder / "queue"), LIVE_STATS=str(folder)
        )
    return env


RELATION_FIELDS = "type_groups visit_ns calls host device distinct edges checked batches reference_ns".split()


def relation_counts(row, mode, state):
    check(
        row["calls"] == row["host"] + row["device"]
        and row["distinct"] <= row["device"],
        row,
    )
    check(bool(row["reference_ns"]) == bool(row["checked"]), row)
    check(row["checked"] == (row["device"] if mode == "audit" else 0), row)
    check(
        row["batches"] <= row["type_groups"] <= min(row["device"], 8 * row["batches"]),
        row,
    )
    if mode == "cpu":
        check(
            all(row[k] == 0 for k in ("device", "type_groups", "edges", "batches")), row
        )
    else:
        check(bool(row["batches"]) == bool(row["device"]), row)
    state["groups"] += row["type_groups"]


PROOF_FIELDS = "clauses admitted wf composite generic verified reference_ns submissions blocks contributing rejected wait_proof_ns".split()


def proof_counts(row, mode, state):
    n = row["admitted"]
    check(0 <= row["composite"] <= row["wf"] <= n <= row["clauses"], row)
    check(row["generic"] + row["wf"] <= n, row)
    check(row["verified"] == (n if mode == "audit" else 0), row)
    check(bool(row["verified"]) == bool(row["reference_ns"]), row)
    check(
        row["submissions"] == int(n > 0) and row["rejected"] == 3 * row["submissions"],
        row,
    )
    check(row["blocks"] == (min(8, (n + 3 + 127) // 128) if n else 0), row)
    check(bool(row["contributing"]) == bool(row["wait_proof_ns"]) == bool(n), row)
    check(row["contributing"] <= min(row["solves"], n), row)
    if mode == "cpu":
        check(n == 0, row)
    state["groups"] += row["blocks"]


def logs(folder, mode, state, relations=False, proofs=False):
    rows = []
    for f in sorted(folder.glob("*.log")):
        head, sample, end = f.read_text().splitlines()
        label, setup, name = head.split()
        elapsed, values = sample.split(" ", 1)
        keys = FIELDS + (
            RELATION_FIELDS if relations else PROOF_FIELDS if proofs else []
        )
        fields = dict(zip(keys, json.loads(values), strict=True))
        if relations:
            relation_counts(fields, mode, state)
        if proofs:
            proof_counts(fields, mode, state)
            if callable(proofs):
                proofs(f, fields, mode, state, name)
        solver = "cpu" if relations or proofs else mode
        n = fields["solves"]
        check(
            label == mode and end == "done" and int(elapsed) > 0 and int(setup) > 0, f
        )
        check(
            fields["cpu"] == (0 if solver.startswith("gpu") else n)
            and fields["gpu"] == (0 if solver == "cpu" else n)
            and fields["audited"] == (n if solver.startswith("audit") else 0),
            f,
        )
        check(
            fields["gpu"] <= fields["groups"] <= 8 * fields["gpu"]
            and fields["regions"] >= n,
            f,
        )
        if name in CORE:
            check((n, fields["regions"]) == CORE[name], (name, fields))
        state["groups"] += fields["groups"]
        rows.append(
            dict(
                name=name,
                pid=int(f.stem),
                elapsed_ns=int(elapsed),
                setup_ns=int(setup),
                **fields,
            )
        )
    return rows


def negative(worker, root, mode, relations=False, proofs=False):
    f = root / ("invalid-" + mode)
    f.mkdir()
    with grid(worker, f, mode) as state:
        program = control.RUSTC if mode == "stock" else worker / "rustc"
        cmd = [
            program,
            "--sysroot",
            control.SYSROOT,
            "--edition=2021",
            "--crate-type=lib",
            "--out-dir",
            f,
            HERE.parent / "resident-regions/escape.rs",
        ]
        p = subprocess.run(
            cmd, capture_output=True, env=options(worker, f, mode), timeout=30
        )
        (f / "diagnostic.txt").write_bytes(p.stderr)
        check(
            p.returncode == 1
            and b"lifetime may not live long enough" in p.stderr
            and b"'a: 'b" in p.stderr
            and not list(f.glob("*.rlib")),
            f,
        )
        rows = logs(f, mode, state, relations, proofs)
        if mode != "stock":
            check(len(rows) == 1 and rows[0]["solves"] == 1, rows)
            if proofs and mode in ("gpu", "audit"):
                check(rows[0]["admitted"] > 0 and rows[0]["submissions"] == 1, rows)
            if relations and mode in ("gpu", "audit"):
                check(
                    all(rows[0][key] > 0 for key in ("device", "distinct", "edges")),
                    rows,
                )
    return digest(f / "diagnostic.txt")


def stop_group(pid):
    with contextlib.suppress(ProcessLookupError):
        os.killpg(pid, signal.SIGKILL)


def trial(worker, root, mode, group, relations=False, proofs=False):
    folder = root / f"{group}-{mode}"
    folder.mkdir()
    # Use the same absolute target name every time. Build scripts can
    # embed OUT_DIR in .rmeta files. Move the fresh tree after timing.
    target = root / "target"
    check(not target.exists(), target)
    env = corpus.build_env(target)
    env["RUSTC"] = str(control.RUSTC)
    if mode != "stock":
        env.update(
            {
                k: v
                for k, v in options(worker, folder, mode).items()
                if k.startswith("LIVE_") or k == "LD_LIBRARY_PATH"
            }
        )
        env.update(
            RUSTC_WRAPPER=str(worker / "rustc"), LIVE_CARGO_SYSROOT=str(control.SYSROOT)
        )
    with grid(worker, folder, mode) as state:
        with (
            (folder / "cargo.jsonl").open("xb") as out,
            (folder / "cargo.stderr").open("xb") as err,
        ):
            start = clock()
            with subprocess.Popen(
                COMMAND,
                cwd=root / "workspace",
                env=env,
                stdout=out,
                stderr=err,
                start_new_session=True,
            ) as run:
                watchdog = threading.Timer(120, stop_group, args=(run.pid,))
                watchdog.start()
                try:
                    run.wait()
                    wall = clock() - start
                finally:
                    watchdog.cancel()
                    watchdog.join()
        check(run.returncode == 0, folder)
        rows = logs(folder, mode, state, relations, proofs)
    messages = [
        json.loads(line) for line in (folder / "cargo.jsonl").read_text().splitlines()
    ]
    artifacts = [m for m in messages if m["reason"] == "compiler-artifact"]
    check(
        messages[-1] == dict(reason="build-finished", success=True)
        and artifacts
        and all(not m["fresh"] for m in artifacts),
        folder,
    )
    if mode != "stock":
        (derive,) = [r for r in rows if r["name"] == "serde_derive"]
        check(derive["solves"] > 0 and derive["total_ns"] > 0, derive)
        expected = Counter(m["target"]["name"].replace("-", "_") for m in artifacts)
        actual = Counter(r["name"] for r in rows)
        check(
            not expected - actual
            and all(actual[k] == 1 for k in (*CORE, "serde_derive")),
            (expected, actual),
        )
    hashes = {}
    release = target / "release"
    for name, (args, expected) in corpus.cases().items():
        binary = release / name
        corpus.check_output(binary, args, expected)
        hashes[name] = digest(binary)
    for name in CORE:
        for ext in ("rlib", "rmeta"):
            (file,) = (release / "deps").glob("lib" + name + "-*." + ext)
            hashes[file.name] = digest(file)
    target.rename(folder / "target")
    data = dict(
        mode=mode,
        group=group,
        wall_ns=wall,
        hashes=hashes,
        rows=rows,
        artifacts=len(artifacts),
        **state,
    )
    save(folder / "sample.json", data)
    print(
        group,
        mode,
        round(wall / 1e6, 2),
        round(state["startup_ns"] / 1e6, 2),
        sum(r["solves"] for r in rows),
        sum(r["regions"] for r in rows),
        flush=True,
    )
    return data


def run(worker, root, relations=False, proofs=False):
    modes = MODES[:3] if relations or proofs else MODES
    audits = ("audit",) if relations or proofs else ("audit", "audit-scc")
    baseline.check_cargo_config(root)
    shutil.copytree(corpus.SUITE, root / "workspace")
    report = dict(
        command=COMMAND,
        cpu_pool=sorted(POOL),
        workers={k: digest(worker / k) for k in ("server", "rustc")},
        trials=[],
    )
    diag = {
        mode: negative(worker, root, mode, relations, proofs)
        for mode in (*modes, *audits)
    }
    check(len(set(diag.values())) == 1, diag)
    report["invalid"] = diag
    # Audit is separate from all wall-time comparisons.
    expected = None
    coverage = None
    oracle = None
    for group in range(-1, len(modes)):
        order = ("stock", *audits) if group < 0 else modes[group:] + modes[:group]
        for mode in order:
            sample = trial(worker, root, mode, group, relations, proofs)
            hashes = sample["hashes"]
            if expected is None:
                expected = hashes
            check(
                hashes == expected, [k for k in hashes if hashes[k] != expected.get(k)]
            )
            if mode != "stock":
                count = sorted(
                    (r["name"], r["solves"], r["regions"])
                    for r in sample["rows"]
                    if r["solves"]
                )
                if coverage is None:
                    coverage = count
                check(count == coverage, (mode, group, count))
                if relations:
                    by_name = {
                        r["name"]: r for r in sample["rows"] if r["name"] in CORE
                    }
                    check(set(by_name) == set(CORE), by_name)
                    check(
                        all(r["calls"] and r["visit_ns"] for r in by_name.values()),
                        by_name,
                    )
                    counts = sorted(
                        (
                            r["name"],
                            r["calls"],
                            r["host"],
                            r["device"],
                            r["distinct"],
                            r["edges"],
                            r["batches"],
                        )
                        for r in sample["rows"]
                    )
                    if mode == "audit":
                        oracle = counts
                        check(
                            all(
                                r["device"] and r["edges"] and r["distinct"]
                                for r in by_name.values()
                            ),
                            by_name,
                        )
                    elif mode == "gpu":
                        check(oracle == counts, "audit and GPU coverage differ")
                    else:
                        check(
                            [c[:2] for c in counts] == [c[:2] for c in oracle],
                            "relation count drift",
                        )
                if proofs:
                    counts = sorted(
                        (
                            r["name"],
                            r["clauses"],
                            r["admitted"],
                            r["wf"],
                            r["composite"],
                            r["generic"],
                            r["contributing"],
                            r.get("goal_counts", ()),
                        )
                        for r in sample["rows"]
                    )
                    if mode == "audit":
                        oracle = counts
                        for name in ("serde_core", "itertools"):
                            (r,) = [r for r in sample["rows"] if r["name"] == name]
                            check(
                                r["contributing"] > 1
                                and r["composite"]
                                and r["generic"],
                                r,
                            )
                    elif mode == "gpu":
                        check(oracle == counts, "audited proof coverage changed")
                    else:
                        check(
                            [c[:2] for c in counts] == [c[:2] for c in oracle],
                            "proof count changed",
                        )
            if group >= 0:
                report["trials"].append(sample)
    report["summary"] = {}
    for m in modes:
        items = [v for v in report["trials"] if v["mode"] == m]

        def med(f):
            return statistics.median(map(f, items)) / 1e6

        report["summary"][m] = dict(
            cargo_ms=med(lambda v: v["wall_ns"]),
            startup_plus_cargo_ms=med(lambda v: v["wall_ns"] + v["startup_ns"]),
            solver_sum_ms=None
            if m == "stock"
            else med(lambda v: sum(r["total_ns"] for r in v["rows"])),
            derive_solver_ms=None
            if m == "stock"
            else med(
                lambda v: sum(
                    r["total_ns"] for r in v["rows"] if r["name"] == "serde_derive"
                )
            ),
        )
    check(
        all(digest(worker / k) == v for k, v in report["workers"].items()),
        "worker drift",
    )
    save(root / "results.json", report)
    print(report["summary"], root, flush=True)


def main(compiler=build, relations=False, proofs=False):
    os.sched_setaffinity(0, POOL)
    check(
        os.sched_getaffinity(0) == POOL
        and not any(k.startswith("LIVE_") for k in os.environ),
        "environment",
    )
    root = Path(
        tempfile.mkdtemp(
            dir=BASE / "runs",
            prefix="mir-relations-"
            if relations
            else "mir-goals-"
            if callable(proofs)
            else "crate-proofs-"
            if proofs
            else "live-regions-",
        )
    )
    print(root, flush=True)
    identity = control.preflight()
    save(root / "identity.json", identity)
    worker = root / "worker"
    worker.mkdir()
    compiler(worker)
    run(worker, root, relations, proofs)


if __name__ == "__main__":
    main()
