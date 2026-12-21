"""Diagnostic GPU full-driver Cargo builds. Results are outside the paired speed gate."""

import argparse
from contextlib import chdir
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time

from build import fingerprint, run, validate
from driver import GPU, HOST, HERE, MODULE, ROOT, metrics, parse, require, sha

sys.path.insert(0, str(HERE.parent.parent / "whole-instances"))
from probe import require_trap

FROZEN = ROOT / "benchmarks"
SEEN = set()


def invoke(*cmd, status=0, **kwargs):
    proc = subprocess.run(cmd, capture_output=True, **kwargs)
    require(proc.returncode == status, (cmd, proc.returncode, proc.stdout, proc.stderr))
    return proc.stdout


def reject(fn, *args):
    try:
        fn(*args)
    except (ValueError, KeyError):
        return
    raise RuntimeError(f"negative accepted by {fn.__name__}")


def check_run(row, expected, *, failure=False):
    units = row["units"]
    require(row["status"] == (101 if failure else 0), row["log"])
    names = [u["stem"].rsplit("-", 1)[0] for u in units]
    require(sorted(names) == sorted(expected), names)
    target = Path(row["target"])
    deps = target / "release/deps"
    require(not list(deps.glob(".resident-*")), "staging leak")
    require(
        not any(f.suffix in (".idx", ".rlink", ".o") for f in deps.iterdir()),
        "leaked intermediate",
    )
    for name, u in zip(names, units):
        require(u["chain"] == fingerprint(row["compiler"]), u["stem"])
        nonce = u["request"]
        require(nonce not in SEEN and str(nonce) == u["command"][4], nonce)
        SEEN.add(nonce)
        receipt = metrics(u["counters"], nonce)
        print(name, receipt, flush=True)
        require(int(receipt["steps"]) > 100000, name)
        if u["status"]:
            require(
                failure and u["device"] and "outputs" not in u and "linker" not in u,
                u["stem"],
            )
            require(receipt["status"] != "0" or receipt["trap"] != "0", receipt)
            continue
        require(
            u["device"] == 0 and receipt["status"] == receipt["trap"] == "0", receipt
        )
        require(u["link"] == ("linker" in u), u["stem"])
        validate(target, u["outputs"])
        dep = (deps / (u["stem"] + ".d")).read_text()
        require(u["chain"] in dep and ".resident-" not in dep, dep)
        require(
            (u["link"] and receipt["empty"] == "0") == ("result.o" in u["products"]),
            u["stem"],
        )
        for f, digest in u["inputs"].items():
            if f.endswith(".rs") or Path(f).parent == deps:
                require(sha(f) == digest, f)
    return dict(zip(names, units))


def archive(row, u):
    deps = Path(row["target"]) / "release/deps"
    lib = deps / ("lib" + u["stem"] + ".rlib")
    meta = lib.with_suffix(".rmeta")
    members = invoke("ar", "t", lib, text=True).splitlines()
    require(
        "lib.rmeta" in members
        and "lib.rmeta-link" in members
        and meta.stat().st_size > 100,
        members,
    )
    native = [n for n in members if n.endswith(".o")]
    if "result.o" in u["products"]:
        require(len(native) == 1, native)
        data = invoke("ar", "p", lib, native[0])
        require(hashlib.sha256(data).hexdigest() == u["products"]["result.o"], native)
    else:
        require(not native, native)
    return lib


def stock_import(folder, lib, name, expression, value):
    source = folder / "stock.rs"
    source.write_text('fn main(){println!("{}",' + expression + ");}\n")
    binary = folder / "stock"
    invoke(
        HOST,
        "--edition=2021",
        source,
        "--extern",
        f"{name}={lib}",
        "-o",
        binary,
        env=dict(os.environ, PATH="/usr/bin:/bin"),
    )
    require(invoke(binary, text=True) == f"{value}\n", binary)


def stock(folder, work, package):
    target = folder / "control"
    start = time.monotonic_ns()
    invoke(
        "cargo",
        "build",
        "--release",
        "--frozen",
        "-j2",
        "-p",
        package,
        cwd=work,
        env=dict(
            os.environ,
            RUSTC=str(HOST),
            CARGO_TARGET_DIR=str(target),
            RUSTC_WRAPPER="",
            RUSTC_WORKSPACE_WRAPPER="",
            CARGO_CACHE_RUSTC_INFO="0",
            CARGO_INCREMENTAL="0",
        ),
    )
    elapsed = (time.monotonic_ns() - start) / 1e6
    print("control", package, elapsed, "ms", flush=True)
    (folder / "control.json").write_text(json.dumps(dict(package=package, ms=elapsed)))
    return target / "release" / package


def check_trace(row):
    dbfile = Path(row["log"]) / "cuda.sqlite"
    require(dbfile.exists(), dbfile)
    with sqlite3.connect(dbfile) as db:
        kernels = list(
            db.execute("""select globalPid,value,start,end,gridX,blockX from CUPTI_ACTIVITY_KIND_KERNEL k
              join StringIds s on s.id=k.shortName order by start""")
        )
        copies = list(
            db.execute(
                "select globalPid,start,end,copyKind,bytes from CUPTI_ACTIVITY_KIND_MEMCPY order by start"
            )
        )
    pids = list(dict.fromkeys(k[0] for k in kernels))
    require(len(pids) == len(row["units"]), kernels)
    for pid, u in zip(pids, row["units"]):
        ks = [k for k in kernels if k[0] == pid]
        cs = [c for c in copies if c[0] == pid]
        expected = ["execute"]
        if u["link"]:
            expected.extend(
                [
                    "validate_compilation",
                    "simplify",
                    "lower_wide",
                    "plan",
                    "write_object",
                ]
            )
        require([k[1].split("::")[-1] for k in ks] == expected, ks)
        require(set(c[3] for c in cs) == {1, 2}, cs)
        require(
            all(
                (end <= ks[0][2] and kind == 1) or (start >= ks[-1][3] and kind == 2)
                for _, start, end, kind, _ in cs
            ),
            cs,
        )
        print(
            "CUDA",
            u["request"],
            ks,
            "H2D,D2H",
            [sum(c[4] for c in cs if c[3] == kind) for kind in (1, 2)],
            flush=True,
        )


def check_exec(row):
    launches = []
    linkers = []
    for f in Path(row["log"]).glob("exec.*"):
        lines = f.read_text(errors="replace").splitlines()
        for line in lines:
            if not line.startswith(("execve(", "execveat(")) or not line.endswith(
                "= 0"
            ):
                continue
            if line.startswith(f'execve("{GPU}",'):
                launches.append(line)
            if re.search(r'/rustc[^/"]*"', line.split(",", 1)[0]):
                require(
                    line.startswith(f'execve("{HOST}",') and '.rs"' not in line, line
                )
                require(
                    not any("openat(" in call and '.rs"' in call for call in lines),
                    line,
                )
                if '"-Zlink-only"' in line:
                    linkers.append(line)
                else:
                    require('"-vV"' in line or '"--print=' in line, line)
    require(len(launches) == len(row["units"]), launches)
    require(len(linkers) == sum("linker" in u for u in row["units"]), linkers)
    for u in row["units"]:
        require(sum(str(u["request"]) in line for line in launches) == 1, u["stem"])


def frozen(folder, package):
    names = ["bench_input", package.replace("-", "_")]
    if package == "args-cli":
        names.append("pico_args")
    binary = stock(folder, FROZEN, package)
    row = run(FROZEN, folder, package, "build")
    units = check_run(row, names)
    lib = archive(row, units["bench_input"])
    stock_import(folder, lib, "bench_input", "bench_input::BIAS", 1)
    if "pico_args" in units:
        archive(row, units["pico_args"])
    out = Path(row["target"]) / "release" / package
    cases = (
        [(["0"], 0), (["123"], 0), (["4096"], 0), (["invalid"], 101)]
        if package == "tiny"
        else [(["-n", "123", "label"], 0), (["--count", "2", "測試"], 0), ([], 101)]
    )
    for args, code in cases:
        actual = invoke(out, *args, status=code)
        require(actual == invoke(binary, *args, status=code), args)
    print(
        "native bytes",
        out.stat().st_size,
        "control bytes",
        binary.stat().st_size,
        flush=True,
    )
    check_run(run(FROZEN, folder, package, "build"), [])


def graph(folder):
    """Change a private module, then a public signature and its dependent."""
    work = folder / "workspace"
    lib = work / "lib/src"
    app = work / "app/src"
    for src, name, dep in [
        (lib, "arithmetic", ""),
        (app, "consumer", '[dependencies]\narithmetic={path="../lib"}'),
    ]:
        src.mkdir(parents=True)
        (src.parent / "Cargo.toml").write_text(
            f'[package]\nname="{name}"\nversion="0.1.0"\nedition="2021"\n{dep}\n'
        )
    (work / "Cargo.toml").write_text(
        '[workspace]\nmembers=["lib","app"]\nresolver="2"\n[profile.release]\ncodegen-units=16\n'
    )
    factor = 17 + secrets.randbelow(20)
    private = lib / "nested.rs"
    public = lib / "lib.rs"
    client = app / "main.rs"

    def scale(n):
        private.write_text(
            f"#[inline(never)] pub fn scale(n:u64)->u64 {{ n.wrapping_mul({n}) }}\n"
        )

    scale(factor)
    public.write_text(
        "mod nested; #[inline(never)] pub fn calculate(n:u64)->u64 {nested::scale(n)+13}\n"
    )
    client.write_text(
        "fn main(){std::process::exit(arithmetic::calculate(3) as i32)}\n"
    )
    invoke("cargo", "generate-lockfile", "--offline", cwd=work)
    units = ["arithmetic", "consumer"]
    expected = 3 * factor + 13
    control = stock(folder, work, "consumer")
    invoke(control, status=expected)

    def build(mode="build", trace=None):
        return run(work, folder, "consumer", mode, trace)

    clean = build(trace="nsys")
    results = check_run(clean, units)
    check_trace(clean)
    target = Path(clean["target"])
    binary = target / "release/consumer"
    invoke(binary, status=expected)
    archive_path = archive(clean, results["arithmetic"])
    stock_import(
        folder, archive_path, "arithmetic", "arithmetic::calculate(3)", expected
    )
    symbols = invoke("nm", "-S", binary, text=True).splitlines()
    for symbol in ("calculate", "scale"):
        (entry,) = [
            line.split()[-1]
            for line in symbols
            if "arithmetic" in line and line.endswith(symbol)
        ]
        print(require_trap(binary, folder / f"trap-{symbol}", entry), flush=True)

    check_run(build(), [])
    checked = build("check")
    checked_units = check_run(checked, units)
    metadata = (
        target / "release/deps" / ("lib" + checked_units["consumer"]["stem"] + ".rmeta")
    )
    require(metadata.stat().st_size == 0, metadata)
    check_run(build("check"), [])
    check_run(build(), [])

    scale(factor + 1)
    edited = build(trace="exec")
    edited_units = check_run(edited, units)
    check_exec(edited)
    invoke(binary, status=expected + 3)
    require(
        results["arithmetic"]["products"]["result.o"]
        != edited_units["arithmetic"]["products"]["result.o"],
        "unchanged body",
    )
    public.write_text(
        "mod nested; #[inline(never)] pub fn calculate(n:u64,b:u64)->u64 {nested::scale(n)+b}\n"
    )
    broken = build()
    broken_units = check_run(broken, units, failure=True)
    require(
        "E0061" in broken_units["consumer"]["diagnostics"], "missing query diagnostic"
    )
    client.write_text(
        "fn main(){std::process::exit(arithmetic::calculate(3,19) as i32)}\n"
    )
    check_run(build(), ["consumer"])
    invoke(binary, status=expected + 9)
    stock_import(
        folder, archive_path, "arithmetic", "arithmetic::calculate(3,19)", expected + 9
    )
    check_run(build(), [])

    # Metadata-only generic rlib with a real monomorphized downstream call.
    public.write_text("pub fn identity<T>(value:T)->T {value}\n")
    client.write_text("fn main(){std::process::exit(arithmetic::identity(3))}\n")
    generic = build()
    generic_units = check_run(generic, units)
    require(
        generic_units["arithmetic"]["receipt"]["empty"] == "1",
        "missing empty-mono marker",
    )
    archive(generic, generic_units["arithmetic"])
    invoke(binary, status=3)

    # No stale or substituted inputs even on a Cargo no-op.
    old = archive_path.with_suffix(".rmeta")
    old.write_bytes(b"stale")
    reject(build)
    u = results["consumer"]
    reject(metrics, u["counters"], u["request"] + 1)
    with chdir(work):
        parse(u["argv"])
        reject(parse, [*u["argv"], "-C", "target-feature=+crc"])
    for f in (HERE, HOST, MODULE, GPU):
        changed = dict(clean["compiler"])
        changed[str(f)] = "changed"
        require(fingerprint(changed) != u["chain"], f)
    check_cpu_rejection(u, folder)


def check_cpu_rejection(unit, folder):
    cmd = list(unit["command"])
    output = folder / "cpu-output"
    cmd[0] = GPU.with_name("cpu")
    cmd[3] = output
    proc = subprocess.run(cmd, text=True, capture_output=True)
    require(
        proc.returncode == 2
        and "use CUDA for native compilation or Cargo" in proc.stderr
        and not output.exists(),
        proc,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "suite", nargs="?", choices=["all", "tiny", "graph", "args-cli"], default="all"
    )
    args = parser.parse_args()
    base = ROOT / "runs/resident-cargo"
    base.mkdir(exist_ok=True)
    for suite in ["tiny", "graph"] if args.suite == "all" else [args.suite]:
        folder = Path(tempfile.mkdtemp(prefix=suite + "-", dir=base))
        print("diagnostic", folder, flush=True)
        if suite == "graph":
            graph(folder)
        else:
            frozen(folder, suite)
