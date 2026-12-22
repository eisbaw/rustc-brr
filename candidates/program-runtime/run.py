"""GX10 object replay for the pinned four-unit compiler package."""

import hashlib
import json
import os
from pathlib import Path
import random
import re
import shutil
from statistics import median
import struct
import subprocess
import sys
import tempfile
from time import perf_counter_ns as clock

from adapt import shared_object
from runtime import identity, require, verify

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from control import tree_digest  # noqa: E402

STATIC = "std panic_unwind object memchr addr2line gimli cfg_if rustc_demangle std_detect hashbrown rustc_std_workspace_alloc miniz_oxide adler2 unwind libc rustc_std_workspace_core alloc core compiler_builtins".split()
EXTRA = [
    "fn baz(x: bool) { let ωmega = café42 + x; }",
    "aβ_9 c_31 🦀",
    "x" + " ident_0" * 345,
]
FROZEN = "fn main() { let answer = 42; }"


def read(p):
    return json.loads(p.read_bytes())


def sha(b):
    return hashlib.sha256(b).hexdigest()


def fnv(b):
    h = 14695981039346656037
    for value in b:
        h = ((h ^ value) * 1099511628211) & ((1 << 64) - 1)
    return h


def write(folder, name, row):
    (folder / name).write_text(json.dumps(row, indent=2, default=str) + "\n")


def output(*args):
    return subprocess.check_output(args, timeout=30, text=True)


def inputs(run, folder):
    info = read(run / "identity.json")
    r = read(run / "results.json")
    require(
        info["parent_revision"] == r["checkout"]["parent"]
        and r["checkout"]["pristine"]
        and info["fork"]["revision"] == r["checkout"]["fork"],
        "clean replay",
    )
    sysroot = Path(info["sysroot"])
    require(tree_digest(sysroot, ["."]) == info["sysroot_sha256"], "wrong sysroot")
    ref = r["traces"]["typed"]["row"]
    deps = run / "targets" / ref["tag"] / "release/deps"
    require(
        ref["tag"] == "trace-typed-gpu" and ref["physical"]["flags"] == 248,
        "GPU origin",
    )
    original = run / "attempts" / ref["tag"] / "native.o"
    q = ref["receipt"]
    obj = original.read_bytes()
    require(sha(obj) == q["object"] and sha(obj[: q["elf_bytes"]]) == q["elf"], "lexer")
    (lexer,) = deps.glob("librustc_lexer-*.rlib")
    require(
        identity(lexer)["sha256"] == q["archive"]
        and subprocess.check_output(["ar", "p", lexer, q["members"][-1]])
        == obj[: q["elf_bytes"]],
        "archive",
    )
    dep = r["config"]["dep"]
    require(identity(deps / dep["file"])["sha256"] == dep["hash"], "unicode")
    xid = (deps / dep["file"]).with_suffix(".rlib")
    pristine = run / "targets/steady-0-stock/release/deps" / xid.name
    require(xid.read_bytes() == pristine.read_bytes(), "changed unicode-xid archive")
    require("XID_Start" in output("nm", "--defined-only", xid), "XID symbols")
    (bench,) = deps.glob("libbench_input-*.rlib")
    sources = [lexer, xid, bench]
    results = {}
    for name in ("native", "cleanup"):
        data = run / "proof/typed" / name
        job = r["proof"]["typed-" + name]
        require(
            job["deps"] == {p.name: identity(p)["sha256"] for p in (lexer, bench)},
            "consumer dependencies",
        )
        request = (data / "request").read_bytes()
        reply = (data / "reply").read_bytes()
        obj = reply[:-16]
        key, product = struct.unpack_from("<QQ", reply, len(obj))
        require((fnv(request), fnv(obj)) == (key, product), "response")
        if name == "native":
            require(
                f"{key:016x}" == ref["physical"]["request"]
                and f"{product:016x}" == ref["physical"]["object"]
                and sha(obj) == job["sha256"]["obj"],
                "physical object",
            )
        dest = folder / (name + ".o")
        dest.write_bytes(obj)
        results[name] = dest
    stdlib = sysroot / "lib/rustlib/aarch64-unknown-linux-gnu/lib"
    (std,) = stdlib.glob("libstd-*.so")
    static = []
    for lib in STATIC:
        (path,) = stdlib.glob("lib" + lib + "-*.rlib")
        static.append(path)
    stock = run / "targets/steady-0-stock/release/compiler"
    require(
        identity(stock)["sha256"] == r["steady"][0]["stock"]["binary"], "stock oracle"
    )
    metadata = dict(
        origin=run,
        source=info["parent_revision"],
        fork=info["fork"]["revision"],
        sysroot=info["sysroot_sha256"],
        physical=ref["physical"],
        lexer=q["elf"],
        inputs=[
            identity(p) for p in [*sources, *results.values(), std, *static, stock]
        ],
    )
    return results, sources, std, static, stock, metadata


def invoke(exe, args, cwd, fail=False):
    begin = clock()
    proc = subprocess.run(
        [exe, *args], cwd=cwd, env={"LC_ALL": "C"}, capture_output=True, timeout=15
    )
    elapsed = clock() - begin
    require(
        proc.returncode == (101 if fail else 0),
        (exe, proc.returncode, proc.stderr[-512:]),
    )
    return proc, elapsed


def link(folder, source, archives, std, static, shared, *, diagnostic=False):
    folder.mkdir()
    dest = folder / "compiler"
    cmd = [
        "gcc",
        "-pie",
        "-Wl,--as-needed,--gc-sections,-z,now,-z,relro,--enable-new-dtags",
    ]
    if diagnostic:
        cmd.extend(["-Wl,-t,-Map=" + str(folder / "layout.map"), "-v"])
    start = clock()
    if shared:
        raw, allocators, pairs = shared_object(source.read_bytes())
        source = folder / "shared.o"
        source.write_bytes(raw)
        rust = [std, "-Wl,-rpath," + str(std.parent)]
    else:
        rust = ["-Wl,--start-group", *static, "-Wl,--end-group"]
    cmd.extend(
        [
            source,
            *archives,
            *rust,
            "-lgcc_s",
            "-lpthread",
            "-lm",
            "-ldl",
            "-lrt",
            "-o",
            dest,
        ]
    )
    prepared = clock()
    result = subprocess.run(cmd, capture_output=True, timeout=30)
    stop = clock()
    (folder / "link.err").write_bytes(result.stderr)
    (folder / "link.out").write_bytes(result.stdout)
    require(not result.returncode, (folder, result.stderr[-700:]))
    record = dict(
        command=cmd,
        total_ns=stop - start,
        prepare_ns=prepared - start,
        gnu_ns=stop - prepared,
        bytes=dest.stat().st_size,
        sha256=identity(dest)["sha256"],
    )
    if shared:
        record.update(allocators=allocators, got=pairs)
    if diagnostic:
        record["crt"] = [
            identity(Path(line))
            for line in result.stdout.decode().splitlines()
            if re.search(r"/\w*crt\w*\.o$", line)
        ]
        require(len(record["crt"]) >= 5, "startup object inventory")
        for args, name in [(["-lWd"], "dynamic"), (["-Wrs"], "symbols")]:
            (folder / (name + ".txt")).write_text(output("readelf", *args, dest))
    write(folder, "link.json", record)
    return dest, record


def study(root):
    folder = Path(tempfile.mkdtemp(prefix="program-runtime-", dir=ROOT / "runs"))
    print(folder, flush=True)
    objects, archives, std, static, stock, r = inputs(root, folder)
    support = Path(os.environ["NIX_BINTOOLS"]) / "nix-support"
    loader = Path((support / "dynamic-linker").read_text().strip())
    underlying = Path((support / "orig-bintools").read_text().strip()) / "bin/ld"
    r["tools"] = [
        identity(p)
        for p in (
            Path(shutil.which("gcc")),
            Path(shutil.which("ld")),
            underlying,
            loader,
        )
    ]
    write(folder, "inputs.json", r)
    r["diagnostics"] = {}
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        args = [FROZEN, "a", "αβ á", *EXTRA, FROZEN * 2048]
        expected = [invoke(stock, [arg], tmp)[0].stdout for arg in args]
        require(expected[:3] == [b"16\n", b"2\n", b"8\n"], "oracle")
        r["outputs"] = [s.decode().strip() for s in expected]
        r["args"] = [dict(length=len(s.encode()), sha256=sha(s.encode())) for s in args]
        for name, source in objects.items():
            for kind in ("static", "shared"):
                key = name + "-" + kind
                d = folder / key
                exe, row = link(
                    d, source, archives, std, static, kind == "shared", diagnostic=True
                )
                row["runtime"] = verify(exe, std, loader, d, row.get("allocators", {}))
                for arg, oracle in zip(args, expected, strict=True):
                    result, _ = invoke(exe, [arg], tmp)
                    require(
                        result.stdout == oracle
                        and result.stderr.count(b"cleanup-marker")
                        == int(name == "cleanup"),
                        "probe",
                    )
                panic, _ = invoke(
                    exe, ["panic"] if name == "cleanup" else [], tmp, True
                )
                message = panic.stderr.decode()
                require(not panic.stdout and "panicked at" in message, "panic")
                if name == "cleanup":
                    require(
                        message.count("cleanup-marker") == 1
                        and message.index("forced-after-input")
                        < message.index("cleanup-marker"),
                        "cleanup",
                    )
                else:
                    require("unwrap()" in message and "None" in message, "unwrap")
                row["panic"] = message
                r["diagnostics"][key] = row
        rng = random.Random(154)
        rows = []
        for i in range(4):
            group = {}
            for kind in rng.sample(["static", "shared"], 2):
                exe, sample = link(
                    folder / f"trial-{i}-{kind}",
                    objects["native"],
                    archives,
                    std,
                    static,
                    kind == "shared",
                )
                require(
                    sample["sha256"] == r["diagnostics"]["native-" + kind]["sha256"],
                    "product drift",
                )
                group[kind] = sample
            for kind in rng.sample(list(group), 2):
                exe = folder / f"trial-{i}-{kind}/compiler"
                for key, arg, oracle in [
                    ("launch", args[0], expected[0]),
                    ("scaled", args[-1], expected[-1]),
                ]:
                    proc, elapsed = invoke(exe, [arg], tmp)
                    require(proc.stdout == oracle and not proc.stderr, "timed output")
                    group[kind][key + "_ns"] = elapsed
            rows.append(group)
    r["groups"] = rows
    r["medians"] = {
        mode: {
            k: median(g[mode][k] for g in rows[1:])
            for k in (
                "total_ns",
                "gnu_ns",
                "prepare_ns",
                "launch_ns",
                "scaled_ns",
                "bytes",
            )
        }
        for mode in rows[0]
    }
    r["paired"] = median(
        g["static"]["total_ns"] / g["shared"]["total_ns"] for g in rows[1:]
    )
    write(folder, "results.json", r)
    print(r["medians"], r["paired"], flush=True)


if __name__ == "__main__":
    study(Path(sys.argv[1]).resolve())
