"""Run only on trusted, local GX10 graph-activity profiles with intact targets."""

import array
import hashlib
import json
import math
import os
from pathlib import Path
import shlex
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time

from compare import CRATES, CONFLICT, Image, compare

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
sys.path.insert(0, str(BASE / "tools"))
import control

POOL = {5, 6, 7, 8, 15, 16, 17, 18}
SYS = control.SYSROOT
FORK = control.CANDIDATE_RUSTC
STAGE = SYS.parent
ENV = {
    k: v
    for k, v in os.environ.items()
    if not k.startswith(("GPU_", "RUSTC_GPU", "OMP_", "GOMP_"))
}
BUILD = dict(ENV, PATH="/usr/local/cuda/bin:/usr/bin:/bin")


def require(ok, detail):
    if not ok:
        raise RuntimeError(detail)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(root, tag, cmd, env=ENV, cwd=BASE, status=0):
    start = time.monotonic_ns()
    p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, timeout=120)
    ns = time.monotonic_ns() - start
    (root / (tag + ".txt")).write_bytes(p.stdout)
    (root / (tag + ".err")).write_bytes(p.stderr)
    with (root / "commands.jsonl").open("a") as log:
        print(
            json.dumps(
                dict(
                    command=list(map(str, cmd)), cwd=str(cwd), ns=ns, code=p.returncode
                )
            ),
            file=log,
        )
    require(p.returncode == status, (tag, p.returncode, p.stderr[:1000]))
    return ns


def build(root):
    tool = root / "read"
    run(
        root,
        "reader",
        [
            STAGE / "stage0/bin/rustc",
            "--sysroot",
            STAGE / "stage0-sysroot",
            "--edition=2024",
            HERE / "oracle.rs",
            "-L",
            SYS / "lib",
            "-L",
            STAGE / "ci-llvm/lib",
            "-o",
            tool,
        ],
        dict(ENV, RUSTC_BOOTSTRAP="1"),
    )
    for name in ("cpu", "early", "gpu"):
        if name == "gpu":
            cmd = ["nvcc", "-ccbin", "/usr/bin/g++", "-arch=sm_121"]
        else:
            cmd = ["g++", "-mcpu=native", "-fopenmp", "-x", "c++"]
            if name == "early":
                cmd.append("-DEARLY")
        run(
            root,
            "build-" + name,
            [*cmd, "-O3", "-std=c++17", HERE / "batch.cu", "-o", root / name],
            BUILD,
        )


def project(root, profile, name, package):
    dst = root / (name + "-declarations")
    dst.mkdir()
    img = dst / "input.qin"
    env = ENV.copy()
    if name == "invalid":
        cwd = dst
        args = [
            "--crate-name",
            name,
            "--crate-type=lib",
            "--edition=2021",
            str(HERE / "invalid.rs"),
            "--out-dir",
            str(dst),
        ]
    else:
        folder = profile / (package + "-stock")
        cwd = folder / "workspace"
        (raw,) = [
            line.split("`")[1]
            for line in (folder / "cargo.stderr").read_text().splitlines()
            if " --crate-name " + name + " " in line
        ]
        tag, rustc, *args = shlex.split(raw)
        require(
            Path(tag) == folder / "tag"
            and Path(rustc) == control.RUSTC
            and args[:2] == ["--crate-name", name],
            raw,
        )
        args = [x for x in args if not x.startswith("-Zself-profile")]
        args[args.index("--out-dir") + 1] = str(dst)
        if name == "serde_core":
            (out,) = (folder / "target/release/build").glob("serde_core-*/out")
            env["OUT_DIR"] = str(out)
    args += ["--sysroot", str(SYS)]
    opts = dict(
        env,
        RUSTC_GPU_QUERY_INPUT=str(img),
        RUSTC_GPU_SOURCE_ABI=control.PIN[:9],
        RUSTC_GPU_QUERY_CANONICAL="1",
        RUSTC_GPU_QUERY_DECLS="1",
    )
    wall = run(root, name + "-projection", [FORK, *args], opts, cwd)
    require(img.read_bytes()[:4] == b"QIN4" and not list(dst.glob("*.r*")), name)
    libs = [
        STAGE / "stage0-sysroot/lib/rustlib/aarch64-unknown-linux-gnu/lib",
        SYS / "lib",
        STAGE / "ci-llvm/lib",
        env.get("LD_LIBRARY_PATH", ""),
    ]
    env["LD_LIBRARY_PATH"] = ":".join(map(str, libs))
    reader = control.RUSTC if name == "invalid" else root / "read"
    run(root, name, [reader, *args], env, cwd, int(name == "invalid"))
    if name == "invalid":
        require(
            b"E0308" in (root / "invalid.err").read_bytes(), "expected a type mismatch"
        )
    return dict(projection_ns=wall, sha256=digest(img), bytes=img.stat().st_size)


def trace(root, images, witness):
    # Independent diagnostic run, excluded from latency measurements.
    result = root / "traced.bin"
    run(
        root,
        "nsys",
        [
            "nsys",
            "profile",
            "--trace=cuda",
            "--sample=none",
            "--cpuctxsw=none",
            "--export=sqlite",
            "-o",
            root / "device",
            root / "gpu",
            result,
            *images,
        ],
        cwd=root,
    )
    require(result.read_bytes() == witness.read_bytes(), "traced output")
    with sqlite3.connect(f"file:{root}/device.sqlite?mode=ro", uri=True) as db:
        ops = db.execute(
            """
            SELECT value,gridX,gridY,blockX,k.start,k.end,k.contextId,k.streamId
            FROM CUPTI_ACTIVITY_KIND_KERNEL k JOIN StringIds ON k.demangledName=id
            ORDER BY k.start"""
        ).fetchall()
        copies = db.execute(
            """
            SELECT copyKind,bytes,start,end,contextId,streamId FROM CUPTI_ACTIVITY_KIND_MEMCPY
            ORDER BY start"""
        ).fetchall()
    require(len(ops) == 17 * 19 and len(copies) == 34, (len(ops), len(copies)))
    require(len({x[-2:] for x in ops + copies}) == 1, "unexpected stream or context")
    request = sum(img.stat().st_size for img in images)
    width = (
        max(int.from_bytes(img.read_bytes()[12:16], "little") for img in images) + 127
    ) // 128
    for i in range(17):
        upload, download = copies[2 * i : 2 * i + 2]
        require(
            upload[:2] == (1, request) and download[:2] == (2, result.stat().st_size),
            (upload, download),
        )
        prev = upload[3]
        for j, stage in enumerate([0, 1] + [2] * 16 + [3]):
            op = ops[19 * i + j]
            require(
                op[0] == f"void kernel<(int){stage}>(Memory, Batch, unsigned int)"
                and op[1:4] == (width, len(images), 128)
                and prev <= op[4] < op[5],
                op,
            )
            prev = op[5]
        require(prev <= download[2], download)
    return dict(kernels=ops, copies=copies, sha256=digest(root / "device.nsys-rep"))


def main():
    profile = Path(sys.argv[1]).resolve(strict=True)
    identity = json.loads((profile / "identity.json").read_text())
    require(
        profile.parent == BASE / "runs" and profile.name.startswith("stock-critical-"),
        profile,
    )
    require(
        identity["revision"] == control.PIN
        and identity["rustc_sha256"] == digest(control.RUSTC)
        and identity["sysroot_sha256"] == control.tree_digest(SYS, ["."]),
        "stock identity",
    )
    os.sched_setaffinity(0, POOL)
    require(
        os.sched_getaffinity(0) == POOL and set(identity["affinity"]) == POOL, "CPU set"
    )
    root = Path(tempfile.mkdtemp(prefix="resident-generics-", dir=BASE / "runs"))
    print(root, flush=True)
    report = dict(
        profile=str(profile),
        cpu_pool=sorted(POOL),
        fork=control.verified_candidate(FORK, identity["fork"]),
        stock=identity["revision"],
        sources={p.name: digest(p) for p in HERE.iterdir() if p.is_file()},
    )
    build(root)
    report["inputs"] = {
        name: project(root, profile, name, pkg)
        for name, pkg in zip(
            (*CRATES, "invalid"),
            ("compiler", "generic", "derive-json", None),
            strict=True,
        )
    }
    images = [root / (n + "-declarations") / "input.qin" for n in CRATES]
    invalid = root / "invalid-declarations/input.qin"
    bad = Image(invalid)
    (site,) = [
        i
        for i, n in enumerate(bad.nodes)
        if bad.text(n[6]) == "Expr" and bad.text(n[7]) == "Assign"
    ]
    env = dict(
        BUILD,
        OMP_NUM_THREADS="8",
        OMP_DYNAMIC="false",
        OMP_PROC_BIND="true",
        OMP_PLACES="threads",
        OMP_WAIT_POLICY="ACTIVE",
    )
    rows = report["trials"] = []
    modes = ["cpu", "gpu", "early"]
    witness = None
    for group in range(3):
        for name in modes[group:] + modes[:group]:
            tag = f"{name}-{group}"
            path = root / (tag + ".bin")
            wall = run(root, tag, [root / name, path, *images], env)
            setup, first, *samples = map(
                float, (root / (tag + ".txt")).read_text().splitlines()
            )
            require(
                len(samples) == 16
                and all(math.isfinite(x) and x > 0 for x in [setup, first, *samples]),
                tag,
            )
            rows.append(
                dict(
                    group=group,
                    mode=name,
                    process_ns=wall,
                    setup_us=setup,
                    first_us=first,
                    samples_us=samples,
                    median_us=statistics.median(samples),
                    sha256=digest(path),
                )
            )
            if witness is None:
                witness = path
            require(path.read_bytes() == witness.read_bytes(), tag)
            print(tag, rows[-1]["median_us"], flush=True)
    report["comparison"] = compare(root, root, root / "gpu-0.bin")
    for name in modes:
        path = root / (name + "-bad.bin")
        run(root, name + "-bad", [root / name, path, invalid], env)
        values = array.array("I", path.read_bytes())
        require(
            len(values) == len(bad.nodes)
            and [i for i, v in enumerate(values) if v >= CONFLICT] == [site]
            and values[site] == CONFLICT,
            name,
        )
    report["trace"] = trace(root, images, witness)
    report["invalid_assignment"] = site
    report["warm_us"] = {
        m: statistics.median(row["median_us"] for row in rows if row["mode"] == m)
        for m in modes
    }
    report["setup_us"] = {
        m: statistics.median(row["setup_us"] for row in rows if row["mode"] == m)
        for m in modes
    }
    (root / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report["warm_us"], report["setup_us"], report["comparison"])
    require(
        not any(row["errors"] for row in report["comparison"].values()),
        "stock type mismatch",
    )
    print(root / "results.json")


if __name__ == "__main__":
    main()
