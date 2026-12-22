"""Whole HIR body type checking on the frozen, trusted Cargo workspace."""

from collections import Counter
import itertools
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / x) for x in ("live-regions", "hir-declarations")]
import build as b  # noqa: E402
import experiment as ex  # noqa: E402
from products import products  # noqa: E402

check = ex.check
FIELDS = "candidates batches admitted queries replaced checked encode_ns submit_ns rebuild_ns reference_ns receivers blocks original".split()
MODES = ("stock", "cpu", "gpu")


def compile_workers(worker):
    worker.mkdir()
    flags = ["-DLIVE_BODIES", b.HERE / "grid.cu", "-O3", "-std=c++17"]
    for deny in [False, True]:
        dest = worker / "deny" if deny else worker
        dest.mkdir(exist_ok=True)
        subprocess.run(
            [
                "nvcc",
                "-ccbin",
                "/usr/bin/g++",
                "-arch=sm_121",
                *(["-DBODY_DENY"] if deny else []),
                *flags,
                "-o",
                dest / "server",
            ],
            env=dict(
                os.environ, PATH="/usr/local/cuda/bin:/usr/bin:/bin", LD_LIBRARY_PATH=""
            ),
            check=True,
        )
    subprocess.run(
        [
            "g++",
            "-x",
            "c++",
            "-fPIC",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-c",
            *flags,
            "-o",
            worker / "queue.o",
        ],
        check=True,
    )
    subprocess.run(
        [
            b.STAGE / "stage0/bin/rustc",
            "--sysroot",
            b.SYS,
            "--edition=2024",
            "--cfg=bootstrap",
            "-L",
            b.STAGE / "stage1/lib",
            "-L",
            b.STAGE / "ci-llvm/lib",
            "-Copt-level=3",
            "-Ccodegen-units=32",
            HERE / "driver.rs",
            "-o",
            worker / "rustc",
            f"-Clink-arg={worker}/queue.o",
            "-Clink-arg=-lstdc++",
            "-Clink-arg=-lc",
            "-Clink-arg=-lgcc",
        ],
        env=dict(b.environment(worker), RUSTC_BOOTSTRAP="1"),
        check=True,
    )


def read(path):
    return json.loads(path.read_bytes())


def receipts(folder, mode):
    rows = []
    for f in sorted(folder.glob("*.body")):
        tag, name, payload = f.read_text().split(" ", 2)
        data = json.loads(payload)
        check(tag == mode and all(type(n) is int and n >= 0 for n in data), f)
        r = dict(zip(FIELDS, data, strict=True))
        n = r["admitted"]
        k = r["candidates"]
        check(
            n <= k
            and r["batches"] == int(k > 0) == int(bool(r["submit_ns"]))
            and r["blocks"] == (0 if mode == "cpu" else min(8, (k + 127) // 128)),
            r,
        )
        check(
            r["replaced"] == n <= r["queries"]
            and r["checked"] == (n if mode == "audit" else 0)
            and r["original"] == r["queries"] - n + r["checked"]
            and bool(r["reference_ns"]) == bool(r["checked"])
            and bool(n) == bool(r["rebuild_ns"])
            and (k == 0 or r["encode_ns"] > 0),
            r,
        )
        a = f.with_suffix(".answers")
        check(bool(n) == a.exists(), a)
        if n:
            outputs = read(a)
            check(
                len(outputs) == n == len({v[1] for v in outputs})
                and r["receivers"] == len({v[3] for v in outputs}),
                a,
            )
            for v in outputs:
                check(
                    len(v) == 16
                    and all(type(x) is int and 0 <= x < 2**32 for x in v)
                    and v[0] == 2
                    and all(v[1:8])
                    and v[3] >= 2**31
                    and v[8:14] == [v[3]] * 3 + [v[5]] * 3
                    and v[14] > 0,
                    v,
                )
        else:
            check(r["receivers"] == 0, r)
        rows.append(
            dict(name=name, pid=int(f.stem), answers=ex.digest(a) if n else "", **r)
        )
    if mode == "stock":
        check(not rows, folder)
    else:
        expected = Counter(
            event["target"]["name"].replace("-", "_")
            for event in map(
                json.loads, (folder / "cargo.jsonl").read_bytes().splitlines()
            )
            if event["reason"] == "compiler-artifact"
        )
        # Cargo's version and target probes produce no artifacts.
        actual = Counter(r["name"] for r in rows if r["name"] not in ("probe", "___"))
        check(actual == expected and sum(actual.values()) == 28, (actual, expected))
        (serde,) = [r for r in rows if r["name"] == "serde_core"]
        check(
            serde["queries"] == 2499
            and serde["replaced"] >= 400
            and serde["receivers"] >= 2,
            serde,
        )
        check(
            sum(r["queries"] == 1033 and r["name"] == "itertools" for r in rows) == 1,
            folder,
        )
    return rows


def compare(rows):
    return sorted(
        tuple(
            r[k]
            for k in (
                "name",
                "answers",
                "queries",
                "candidates",
                "admitted",
                "receivers",
            )
        )
        for r in rows
    )


def groups(rows):
    return sum(r["blocks"] for r in rows)


def rejection(folder):
    log = (folder / "cargo.stderr").read_text()
    events = [
        json.loads(line) for line in (folder / "cargo.jsonl").read_text().splitlines()
    ]
    check(
        "invalid body verdict" in log
        and "could not compile `serde_core`" in log
        and events[-1] == dict(reason="build-finished", success=False)
        and not any(
            m["reason"] == "compiler-artifact" and m["target"]["name"] == "serde_core"
            for m in events
        ),
        folder,
    )
    check(not list((folder / "target").rglob("libserde_core*")), folder)


def trial(root, group, mode, deny_blocks=None):
    worker = root / "worker"
    deny = deny_blocks is not None
    folder = root / f"{group}-{mode}"
    folder.mkdir()
    target = root / "target"
    check(not target.exists(), target)
    env = dict(ex.corpus.build_env(target), RUSTC=str(ex.control.RUSTC))
    if mode != "stock":
        env.update(
            RUSTC_WRAPPER=str(worker / "rustc"),
            LIVE_STATS=str(folder),
            LIVE_CARGO_SYSROOT=str(ex.control.SYSROOT),
            LD_LIBRARY_PATH=b.environment(worker)["LD_LIBRARY_PATH"],
            LIVE_MODE=mode,
            LIVE_QUEUE=str(folder / "queue"),
        )
    with ex.grid(worker / "deny" if deny else worker, folder, mode) as state:
        with (
            (folder / "cargo.jsonl").open("xb") as out,
            (folder / "cargo.stderr").open("xb") as err,
        ):
            start = ex.clock()
            with subprocess.Popen(
                ex.COMMAND,
                env=env,
                cwd=root / "workspace",
                stdout=out,
                stderr=err,
                start_new_session=True,
            ) as p:
                watchdog = threading.Timer(120, ex.stop_group, args=(p.pid,))
                watchdog.start()
                try:
                    p.wait()
                    wall = ex.clock() - start
                finally:
                    watchdog.cancel()
                    watchdog.join()
        target.rename(folder / "target")
        check(p.returncode == (101 if deny else 0), folder)
        if deny:
            rejection(folder)
            state["groups"] = deny_blocks
            rows = []
        else:
            rows = receipts(folder, mode)
            state["groups"] = groups(rows)
    sample = dict(
        group=group, mode=mode, wall_ns=wall, exit=p.returncode, rows=rows, **state
    )
    ex.save(folder / "sample.json", sample)
    print(
        group,
        mode,
        round(wall / 1e6, 3),
        next((r for r in rows if r["admitted"]), {}) if group < 0 else "",
        flush=True,
    )
    return sample


def sequence():
    return [
        (-1, "stock"),
        (-1, "audit"),
        *(
            (g, m)
            for g, order in enumerate(itertools.permutations(MODES))
            for m in order
        ),
        (-2, "gpu"),
    ]


def verify(root):
    base = products(root / "-1-stock")
    inventory = None
    samples = []
    for group, mode in sequence():
        folder = root / f"{group}-{mode}"
        r = read(folder / "sample.json")
        check(
            (group, mode) == (r["group"], r["mode"])
            and type(r["wall_ns"]) is int
            and r["wall_ns"] > 0
            and type(r["startup_ns"]) is int
            and (
                r["startup_ns"] > 0
                if mode in ("gpu", "audit")
                else r["startup_ns"] == 0
            ),
            folder,
        )
        if group == -2:
            rejection(folder)
            check(r["exit"] == 101 and r["groups"] == samples[1]["groups"] > 0, folder)
        else:
            rows = receipts(folder, mode)
            check(
                r["exit"] == 0
                and r["rows"] == rows
                and r["groups"] == groups(rows)
                and products(folder) == base,
                folder,
            )
            if mode != "stock":
                if inventory is None:
                    inventory = compare(rows)
                check(compare(rows) == inventory, folder)
            samples.append(r)
        if mode in ("gpu", "audit"):
            check(
                (folder / "completion.txt").read_text() == f"done {r['groups']}\n",
                folder,
            )
    times = {m: [v["wall_ns"] for v in samples[2:] if v["mode"] == m] for m in MODES}
    ms = {k: statistics.median(v) / 1e6 for k, v in times.items()}
    cold = (
        statistics.median(
            v["wall_ns"] + v["startup_ns"] for v in samples[2:] if v["mode"] == "gpu"
        )
        / 1e6
    )
    wins = {
        c: sum(g < t for g, t in zip(times["gpu"], times[c], strict=True))
        for c in ("stock", "cpu")
    }
    med = {}
    for mode in ("cpu", "gpu"):
        serde = [
            r
            for v in samples[2:]
            if v["mode"] == mode
            for r in v["rows"]
            if r["name"] == "serde_core"
        ]
        med[mode] = {
            k: statistics.median(r[k] for r in serde)
            for k in [
                "encode_ns",
                "submit_ns",
                "rebuild_ns",
                "original",
                "replaced",
                "receivers",
            ]
        }
    result = dict(median_ms=ms, cold_ms=cold, wins=wins, serde=med, artifacts=len(base))
    print(result, flush=True)
    return result


def main():
    os.sched_setaffinity(0, ex.POOL)
    check(
        os.sched_getaffinity(0) == ex.POOL
        and not any(k.startswith("LIVE_") for k in os.environ),
        "environment",
    )
    root = Path(tempfile.mkdtemp(dir=ex.BASE / "runs", prefix="hir-bodies-"))
    print(root, flush=True)
    ident = ex.control.preflight()
    ex.save(root / "identity.json", ident)
    ex.baseline.check_cargo_config(root)
    worker = root / "worker"
    compile_workers(worker)
    hashes = {k: ex.digest(worker / k) for k in ("rustc", "server", "deny/server")}
    check(hashes["server"] != hashes["deny/server"], "fault worker")
    shutil.copytree(ex.corpus.SUITE, root / "workspace")
    for group, mode in sequence():
        trial(
            root,
            group,
            mode,
            read(root / "-1-audit/sample.json")["groups"] if group == -2 else None,
        )
    check(
        ident == ex.control.preflight()
        and all(ex.digest(worker / k) == v for k, v in hashes.items()),
        "worker identity",
    )
    ex.save(
        root / "results.json",
        dict(summary=verify(root), workers=hashes, command=ex.COMMAND),
    )


if __name__ == "__main__":
    if len(sys.argv) == 2:
        path = Path(sys.argv[1])
        record = read(path / "results.json")
        check(
            record["command"] == ex.COMMAND
            and record["workers"]["server"] != record["workers"]["deny/server"],
            path,
        )
        check(verify(path) == record["summary"], path)
    else:
        main()
