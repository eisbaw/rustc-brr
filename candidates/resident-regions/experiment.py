"""Run on GX10 against a trusted graph-activity stock directory with intact targets."""

from collections import Counter
import array
import json
import math
import os
from pathlib import Path
import runpy
import shlex
import sqlite3
from statistics import median
import sys
import tempfile
import time
from types import SimpleNamespace

from graphs import pack, require, CRATES

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "resident-generics"))
bench = SimpleNamespace(**runpy.run_path(str(HERE.parent / "resident-generics/run.py")))
control = bench.control
PACKAGES = ("compiler", "generic", "derive-json")
# Require the complete set observed in the initial independent stock dump.
COUNTS = dict(zip(CRATES, (73, 1294, 2335), strict=True))


def union(spans):
    end = total = 0
    for a, b in sorted(spans):
        total += max(0, b - max(end, a))
        end = max(end, b)
    return total


def attribution(folder, name):
    (data,) = folder.glob(name + "-*.mm_profdata")
    pid = int(data.stem.split("-")[-1])
    spans = {}
    for e in json.loads((folder / "chrome_profiler.json").read_text()):
        if e["ph"] != "X" or e["pid"] != pid:
            continue
        label = e["name"]
        if label in (
            "mir_borrowck",
            "typeck_root",
            "LLVM_module_codegen_emit_obj",
        ) or label.startswith("borrowck_"):
            spans.setdefault(label, []).append((e["ts"], e["ts"] + e["dur"]))
    require("mir_borrowck" in spans and "typeck_root" in spans, name)
    spans["dataflow_union"] = [
        s for k, v in spans.items() if k.startswith("borrowck_dataflow_") for s in v
    ]
    return dict(
        profile=bench.digest(data), unions_us={k: union(v) for k, v in spans.items()}
    )


def project(root, folder, name):
    out = root / name
    out.mkdir()
    env = bench.ENV.copy()
    if name == "escape":
        cwd = out
        args = [
            "--crate-type=lib",
            "--edition=2021",
            HERE / "escape.rs",
            "--out-dir",
            out,
        ]
    else:
        cwd = folder / "workspace"
        (line,) = [
            line.split("`")[1]
            for line in (folder / "cargo.stderr").read_text().splitlines()
            if f" --crate-name {name} " in line
        ]
        tag, rustc, *args = shlex.split(line)
        require(
            Path(tag) == folder / "tag"
            and Path(rustc) == control.RUSTC
            and args[:2] == ["--crate-name", name],
            line,
        )
        args = [a for a in args if not a.startswith("-Zself-profile")]
        args[args.index("--out-dir") + 1] = out
        if name == "serde_core":
            (build,) = (folder / "target/release/build").glob("serde_core-*/out")
            env["OUT_DIR"] = str(build)
    ns = bench.run(
        root,
        name,
        [control.RUSTC, *args, "-Zdump-mir=nll", f"-Zdump-mir-dir={out}"],
        env,
        cwd,
        int(name == "escape"),
    )
    if name == "escape":
        require(
            "lifetime may not live long enough" in (root / "escape.err").read_text()
            and not list(out.glob("*.rlib")),
            name,
        )
        (labels,) = out.glob("*.all.dot")
        labels = labels.read_text().replace("\\", "")
        require("'?1 ('b)" in labels and "'?2 ('a)" in labels, labels)
    return ns


MODES = {
    "cpu": ("cpu", "full"),
    "full": ("gpu", "full"),
    "resident": ("gpu", "resident"),
    "warp-full": ("warp", "full"),
    "warp-resident": ("warp", "resident"),
}


def trace(root, mode, request, answer):
    worker, kind = MODES[mode]
    answer = answer[kind]
    prefix = "cuda-" + mode
    result = root / (prefix + ".bin")
    bench.run(
        root,
        prefix,
        [
            "nsys",
            "profile",
            "--sample=none",
            "--trace=cuda",
            "--cpuctxsw=none",
            "--export=sqlite",
            "-o",
            root / prefix,
            root / worker,
            request,
            result,
            kind,
        ],
        cwd=root,
    )
    require(result.read_bytes() == answer, prefix)
    with sqlite3.connect(f"file:{root}/{prefix}.sqlite?mode=ro", uri=True) as db:
        ops = db.execute("""SELECT value,gridX,blockX,k.start,k.end,k.contextId,k.streamId
            FROM CUPTI_ACTIVITY_KIND_KERNEL k JOIN StringIds ON k.demangledName=id ORDER BY k.start""").fetchall()
        copies = db.execute("""SELECT copyKind,bytes,start,end,contextId,streamId
            FROM CUPTI_ACTIVITY_KIND_MEMCPY ORDER BY start""").fetchall()
    require(
        len(ops) == 17
        and len(copies) == 34
        and len({x[-2:] for x in ops + copies}) == 1,
        prefix,
    )
    blocks = int.from_bytes(request.read_bytes()[:4], "little")
    samples = []
    for i, op in enumerate(ops):
        up, down = copies[2 * i : 2 * i + 2]
        require(
            up[:2] == (1, request.stat().st_size) and down[:2] == (2, len(answer)),
            (up, down),
        )
        require(
            op[0]
            == f"void regions<(bool){int(worker == 'warp')}>(const unsigned int *, unsigned int *)"
            and op[1:3] == (blocks, 128)
            and up[2] < up[3] <= op[3] < op[4] <= down[2] < down[3],
            op,
        )
        samples.append((up[3] - up[2], op[4] - op[3], down[3] - down[2]))
    return dict(ops=ops, copies=copies, median_ns=list(map(median, zip(*samples[1:]))))


def measure(root, request, answer):
    env = dict(
        bench.BUILD,
        OMP_NUM_THREADS="8",
        OMP_DYNAMIC="false",
        OMP_PROC_BIND="true",
        OMP_PLACES="threads",
        OMP_WAIT_POLICY="ACTIVE",
    )
    trials = []
    modes = list(MODES)
    for group in range(len(modes)):
        for mode in modes[group:] + modes[:group]:
            worker, kind = MODES[mode]
            tag = mode + "-" + str(group)
            path = root / (tag + ".bin")
            wall = bench.run(root, tag, [root / worker, request, path, kind], env)
            setup, first, *samples = map(
                float, (root / (tag + ".txt")).read_text().splitlines()
            )
            require(
                len(samples) == 16
                and all(math.isfinite(x) and x > 0 for x in (setup, first, *samples)),
                tag,
            )
            require(path.read_bytes() == answer[kind], tag)
            trials.append(
                dict(
                    group=group,
                    mode=mode,
                    process_ns=wall,
                    setup_us=setup,
                    first_us=first,
                    samples_us=samples,
                    median_us=median(samples),
                )
            )
            print(tag, trials[-1]["median_us"], flush=True)
    return trials


def main():
    profile = Path(sys.argv[1]).resolve(strict=True)
    require(
        profile.parent == bench.BASE / "runs"
        and profile.name.startswith("stock-critical-"),
        profile,
    )
    identity = json.loads((profile / "identity.json").read_text())
    require(
        identity["revision"] == control.PIN
        and identity["rustc_sha256"] == bench.digest(control.RUSTC)
        and identity["sysroot_sha256"] == control.tree_digest(bench.SYS, ["."]),
        "stock identity",
    )
    os.sched_setaffinity(0, bench.POOL)
    require(
        os.sched_getaffinity(0) == bench.POOL == set(identity["affinity"]), "affinity"
    )
    root = Path(tempfile.mkdtemp(prefix="lifetime-", dir=bench.BASE / "runs"))
    print(root, flush=True)
    report = dict(
        profile=str(profile),
        cpu_pool=sorted(bench.POOL),
        stock=identity["revision"],
        sources={p.name: bench.digest(p) for p in HERE.iterdir() if p.is_file()},
        attribution={},
        dump_ns={},
    )
    for name in ("cpu", "gpu", "warp"):
        cmd = (
            [
                "g++",
                "-x",
                "c++",
                "-mcpu=native",
                "-fopenmp",
                "-Wall",
                "-Wextra",
                "-Werror",
            ]
            if name == "cpu"
            else ["nvcc", "-ccbin", "/usr/bin/g++", "-arch=sm_121"]
        )
        if name == "warp":
            cmd.append("-DWARP")
        bench.run(
            root,
            "build-" + name,
            [*cmd, "-O3", "-std=c++17", HERE / "solve.cu", "-o", root / name],
            bench.BUILD,
        )
    report["workers"] = {m: bench.digest(root / m) for m in ("cpu", "gpu", "warp")}
    for name, pkg in zip(CRATES, PACKAGES, strict=True):
        folder = profile / (pkg + "-stock")
        report["attribution"][name] = attribution(folder, name)
        report["dump_ns"][name] = project(root, folder, name)
    project(root, None, "escape")
    bad, expected, _ = pack(root, ("escape",))
    require(array.array("I", expected[:16]).tolist() == [0, 0, 2, 0], "expected 'a: 'b")
    (root / "bad.raw").write_bytes(bad)
    for mode in ("cpu", "gpu", "warp"):
        result = root / (mode + "-bad.bin")
        bench.run(
            root,
            mode + "-bad",
            [root / mode, root / "bad.raw", result, "full"],
            dict(bench.BUILD, OMP_NUM_THREADS="8", OMP_DYNAMIC="false"),
        )
        require(result.read_bytes() == expected, mode)
    start = time.monotonic_ns()
    raw, expected, bodies = pack(root)
    report["pack_and_oracle_ns"] = time.monotonic_ns() - start
    report["bodies"] = bodies
    report["totals"] = {}
    for name in CRATES:
        selected = [v for k, v in bodies.items() if k.startswith(name + ".")]
        require(len(selected) == COUNTS[name], (name, len(selected)))
        report["totals"][name] = dict(
            sum(map(Counter, selected), Counter()), bodies=len(selected)
        )
    require(len(bodies) == sum(COUNTS.values()), "body count")
    request = root / "input.raw"
    request.write_bytes(raw)
    answer = dict(
        full=expected, resident=expected[: 4 * int.from_bytes(raw[8:12], "little")]
    )
    report["input_sha256"] = bench.digest(request)
    trials = report["trials"] = measure(root, request, answer)
    report["trace"] = {k: trace(root, k, request, answer) for k in MODES if k != "cpu"}
    for key in ("median_us", "setup_us"):
        report[key] = {
            m: median(t[key] for t in trials if t["mode"] == m) for m in MODES
        }
    require(
        all(bench.digest(root / m) == d for m, d in report["workers"].items()),
        "worker drift",
    )
    (root / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report["totals"], report["median_us"], report["setup_us"])
    print(root / "results.json")


if __name__ == "__main__":
    main()
