"""Frozen four-unit Cargo graph and the native witnesses shared by later schedules."""
from array import array
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "whole-instances"))
from check_instances import check, control, member, require, sha
from probe import require_trap
import baseline
import corpus

PACKAGE = "compiler"
SELECTED = ("unicode_xid", "rustc_lexer")
UNITS = {*SELECTED, "bench_input", PACKAGE}
EXTRA = [("αβ a\u0301", 8), ("α", 3), ("a\u0301", 4)]
WITNESSES = {"unicode_xid": ("is_xid_start", "is_xid_continue"), "rustc_lexer": ("first_token",)}


def settings(mode, backend=check.WORKER):
    require(mode in ("stock", "disabled", "llvm", "gpu"), mode)
    result = {"RUSTC": str(control.RUSTC if mode == "stock" else check.RUSTC)}
    if mode in ("llvm", "gpu"):
        result.update(RUSTC_GPU_WHOLE=",".join(SELECTED), RUSTC_GPU_WIDE=SELECTED[1],
                      RUSTC_GPU_INSTANCES="1", RUSTC_GPU_BACKEND="llvm" if mode == "llvm" else str(backend))
    return result


def env(target, mode, backend=check.WORKER):
    base = {k: v for k, v in corpus.build_env(target).items() if not k.startswith(("GPU_", "RUSTC"))}
    return dict(base, **settings(mode, backend))


def workspace(root):
    root.mkdir()
    return shutil.copytree(corpus.SUITE, root / "workspace"), root / "target"


def outputs(binary, delta=0):
    args, expected = corpus.cases()[PACKAGE]
    corpus.check_output(binary, args, expected + delta)
    for arg, value in EXTRA:
        corpus.check_output(binary, [arg], value + delta)


def fingerprint(data):
    # Independent check of the trusted local receipt (FNV-1a, not authentication).
    h = 0xcbf29ce484222325
    for byte in data:
        h = (h ^ byte) * 0x100000001b3 & 0xffffffffffffffff
    return f"{h:016x}"


def receipts(stderr, expected=SELECTED):
    rows = [dict(x.split("=", 1) for x in line.split()[2:]) for line in stderr.splitlines()
            if line.startswith("GPU receipt ")]
    require([r["crate"] for r in rows] == list(expected), f"wrong dispatches {rows}")
    return {r["crate"]: r for r in rows}


def text_symbols(path):
    # Keep duplicate and internal definitions, including .llvm.* suffixes.
    out = subprocess.check_output(["nm", "--defined-only", path], text=True,
                                  stderr=subprocess.PIPE)
    return [f[2] for line in out.splitlines()
            if len(f := line.split()) == 3 and f[1] in ("t", "T", "w", "W")]


def unique_root(definitions, linked, name, fn):
    roots = [s for s in definitions if name in s and fn in s]
    matches = [s for s in linked if name in s and fn in s]
    require(len(roots) == 1 and roots == matches, f"absent or duplicate entry {fn} {roots} {matches}")
    return roots[0]


def archives(units, binary, mode, stderr, reference=None, probes=None):
    """Reconcile both Cargo members with real worker bytes. Check probes outside timing."""
    gpu = mode == "gpu"
    linked = text_symbols(binary)
    rows = receipts(stderr, SELECTED if gpu else ())
    result = {}
    for i, name in enumerate(SELECTED):
        unit, = [u for u in units if u["target"]["name"] == name]
        archive, = [Path(p) for p in unit["filenames"] if p.endswith(".rlib")]
        listing = check.members(archive)
        info = result[name] = dict(members=listing, bytes=archive.stat().st_size)
        if gpu:
            obj = member(archive)
            rec = rows[name]
            require(fingerprint(obj) == rec["object"], f"receipt mismatch {name}")
            info.update(receipt=rec, object=sha(obj), elf=len(obj))
            if reference:
                req = (reference / name / "request").read_bytes()
                reply = (reference / name / "reply").read_bytes()
                require(obj == reply[:-16] and rec["request"] == fingerprint(req),
                        f"capture mismatch {name}")
                w = array("I", req)
                require(w[0] == 0x36555047 + (i << 24) and len(req) == 4*w[1], name)
                count = sum(w[j] == 1 for j in range(6, 6 + w[2]*12, 12))
                require(count == (12, 86)[i], (name, count))
                info.update(upload=len(req), functions=count, items=w[2], ops=w[3], cgus=w[4])
        else:
            require(not any("resident_gpu" in s for s in listing), f"GPU object in {mode}")
        if mode not in ("llvm", "gpu"):
            continue
        definitions = text_symbols(archive)
        probes_hit = {}
        for fn in WITNESSES[name]:
            symbol = unique_root(definitions, linked, name, fn)
            if probes:
                args = {"first_token": corpus.cases()[PACKAGE][0],
                        "is_xid_start": [EXTRA[1][0]], "is_xid_continue": [EXTRA[2][0]]}[fn]
                clone = probes / fn
                probes_hit[fn] = require_trap(binary, clone, symbol, args)
                if fn == "first_token":
                    probes_hit["unicode"] = require_trap(binary, probes / "first-unicode",
                                                         symbol, [EXTRA[0][0]])
                else:
                    corpus.check_output(clone, *corpus.cases()[PACKAGE])
        info.update(definitions=len(definitions), probes=probes_hit)
    return result


def inspect(log, target, mode, *, rebuilt=UNITS, delta=0, **kwargs):
    units = [m for m in map(json.loads, log.with_suffix(".jsonl").read_text().splitlines())
             if m["reason"] == "compiler-artifact"]
    names = [u["target"]["name"] for u in units]
    require(set(names) == UNITS and len(names) == len(UNITS), f"unexpected graph {names}")
    actual = {name for name, u in zip(names, units) if not u["fresh"]}
    require(actual == rebuilt, f"{log}: expected rebuild {rebuilt}, got {actual}")
    binary = target / "release" / PACKAGE
    outputs(binary, delta)
    stderr = log.with_suffix(".stderr").read_text()
    libraries = archives(units, binary, mode, stderr, **kwargs)
    return dict(rebuilt=sorted(actual), libraries=libraries, binary=sha(binary.read_bytes()))


def build(record, work, target, mode, *, backend=check.WORKER, **kwargs):
    record.mkdir()
    log = record / "cargo"
    row = baseline.invoke(corpus.build_command(PACKAGE, "release"), work, env(target, mode, backend), log)
    row.update(inspect(log, target, mode, **kwargs))
    return row
