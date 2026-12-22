"""Diagnostic-only schedules for lane ownership and deterministic rejection."""

from pathlib import Path
import re
import struct
import subprocess

BASE = Path(__file__).resolve().parents[1]


def scalar(scope, values, padding=0):
    root = b"""#![no_std]
use chars::ops;
pub use chars::VALUE;
mod chars;
pub trait Lookup { fn present(self)->bool; }
impl Lookup for char { fn present(self)->bool { ops::contains(self) } }
"""
    module = b"""pub const VALUE:(u64,u64,u64)=(1,2,3);
fn lookup(c:char,r:&[char])->bool{
use core::cmp::Ordering::{Equal,Greater,Less};
r.binary_search_by(|&x|{if x<c { Less } else if x>c { Greater } else { Equal }}).is_ok()
}
pub mod ops {
static DATA:&[char]=&[VALUES];
pub fn contains(c:char)->bool{super::lookup(c,DATA)}
}
""".replace(b"VALUES", values)
    data = bytearray(struct.pack("<II", 3, 1))
    for name, body in [
        (b"lib", root),
        (b"chars", b"// padding\n" * padding + module),
        (b"slice", (BASE / "source-unicode/slice.tmpl").read_bytes()),
    ]:
        data += struct.pack("<II", len(name), len(body)) + name + body
    words = (56 + len(data) + 3) // 4
    return (
        struct.pack("<4s5I", b"SRC4", words, len(data), 32, 0, 0)
        + scope
        + data.ljust(words * 4 - 56, b"\0")
    )


def spans(raw):
    for spec in re.finditer(rb"static XID_(?:Start|Continue)_table:", raw):
        yield spec.start(), raw.index(b"];", spec.end())


def fixtures(raw):
    scope = raw[24:56]
    for name, values, pad in [
        ("empty", b"", 0),
        ("one", b"'z'", 0),
        ("blank", b"  'a' , // break\n  'b' ,", 0),
        ("multiple-tiles", b"'z','z'", 7800),
        ("maximum", b"'x'," * 2048, 0),
    ]:
        yield name, scalar(scope, values, pad), None
    overflow = scalar(scope, b"'x'," * 2049)
    yield "overflow", overflow, overflow.rindex(b"'x'") - 56
    # The second source has a different row count from the registry file.
    # An unexpected delimiter must never become an ignored part of the row.
    for name, values, token in [
        ("missing-comma", b"'x' 'y'", b"'y'"),
        ("double-comma", b"'x',,'z'", b",'z'"),
        ("nested", b"['v']", b"['v']"),
    ]:
        trial = scalar(scope, values)
        yield name, trial, trial.index(token) - 56
    positions = [
        m.start()
        for start, end in spans(raw)
        for m in re.compile(rb"'\\u\{[0-9a-f]+\}'").finditer(raw, start, end)
    ]
    for name, errors in [
        ("bad-last", [positions[-1]]),
        ("two-invalid", [positions[301], positions[-3]]),
    ]:
        trial = bytearray(raw)
        for start in errors:
            trial[start + 4] = ord("g")
        yield name, bytes(trial), min(errors) - 56


def witness(g, root, raw, reply):
    srv = g.worker.Service(
        root / "lanes",
        slots=1,
        warm=True,
        executable=g.c.ROOT / "runs/graph-resident/gpu",
    )
    srv.settings.update(GPU_PARALLEL_TABLES="1", GPU_TABLE_WITNESS="1")
    with srv:
        env = dict(g.g.check.env_for(srv.path), **srv.env, GPU_SSA_MASK="31")
        observed = subprocess.check_output(
            [g.worker.CLIENT], input=raw, env=env, timeout=30
        )
        g.require(
            observed == reply and srv.completed(1)[0]["request"] == g.checksum(raw),
            "witness changed product",
        )
    rows = [
        {k: int(v) for k, v in g.worker.fields(s).items()}
        for s in srv.log.read_text().splitlines()
        if s.startswith("table_row ")
    ]
    rows.sort(key=lambda r: (r["table"], r["row"]))
    pattern = re.compile(rb"\('\\u\{([0-9a-f]+)\}', '\\u\{([0-9a-f]+)\}'\)")
    pairs = [
        (table, slot, pair)
        for table, (start, end) in enumerate(spans(raw))
        for slot, pair in enumerate(pattern.finditer(raw, start, end))
    ]
    g.require(
        len(rows) == len(pairs) == 1484,
        ("missing row witnesses", len(rows), len(pairs)),
    )
    for i, (r, (table, slot, pair)) in enumerate(zip(rows, pairs)):
        lo, hi = (int(v, 16) for v in pair.groups())
        # SRC4's bounded IR reserves 24 item records and 96 operations
        # per item. Each static owns space for 2048 pairs plus a slice.
        data_base = 6 + 24 * (12 + 48 + 22 * 96)
        destination = data_base + table * (2048 * 2 + 4) + slot * 2
        g.require(
            (r["table"], r["row"], r["lo"], r["hi"], r["start"], r["at"])
            == (table, slot, lo, hi, pair.start() - 56, destination),
            (i, r),
        )
    lanes = {(r["block"], r["thread"]) for r in rows}
    g.require(
        len(lanes) == len(rows) and len({r["at"] for r in rows}) == len(rows),
        "overlapping row writers",
    )
    return dict(
        rows=len(rows),
        blocks=len({r["block"] for r in rows}),
        writers=len(lanes),
        distinct_threads=len({r["thread"] for r in rows}),
        sha=srv.digest,
    )


def run(g, root, report, raw):
    observed = witness(g, root, raw, (root / "original/reply").read_bytes())
    folder = root / "fixtures"
    folder.mkdir()
    tests = list(fixtures(raw))
    result = {}
    for name, request, offset in tests:
        path = folder / name
        path.mkdir()
        (path / "request").write_bytes(request)
        result[name] = dict(request=g.checksum(request), offset=offset)
    for mode in ("cpu", "cpu-indexed", "serial", "parallel"):
        dev = "cpu" if mode.startswith("cpu") else "gpu"
        srv = g.worker.Service(
            root / ("fixtures-" + mode),
            slots=1,
            warm=True,
            poison=True,
            executable=g.c.ROOT / "runs/graph-resident" / dev,
        )
        if mode in ("parallel", "cpu-indexed"):
            srv.settings["GPU_PARALLEL_TABLES"] = "1"
        with srv:
            env = dict(g.g.check.env_for(srv.path), **srv.env, GPU_SSA_MASK="31")
            count = 0
            for name, request, offset in tests + [tests[-1]] * 3 + [tests[1]]:
                count += 1
                reply = subprocess.check_output(
                    [g.worker.CLIENT], input=request, env=env, timeout=30
                )
                path = folder / name / "reply"
                if not path.exists():
                    path.write_bytes(reply)
                g.require(path.read_bytes() == reply, (name, mode, "mismatch"))
                if offset is None:
                    g.require(reply.startswith(b"\x7fELF"), (name, mode, reply[:16]))
                else:
                    g.require(
                        reply[:-16] == struct.pack("<4sIII", b"HIR!", 9, offset, 0),
                        (name, mode, offset, reply[:16]),
                    )
                row = srv.completed(count)[-1]
                g.require(
                    row["request"] == result[name]["request"]
                    and row["object"] == g.checksum(reply[:-16]),
                    (name, mode),
                )
                result[name][mode] = row["object"]
    print("verified lanes", observed, "fixture count", len(tests), flush=True)
    return dict(witness=observed, fixtures=result)
