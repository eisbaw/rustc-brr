"""Measure device-only source analysis. Stock HIR is a separate, post-run comparator."""

from collections import Counter
import json
import os
from pathlib import Path
import random
import shutil
import sqlite3
from statistics import median
import struct
import subprocess
import sys
import tempfile
from time import monotonic_ns as clock

import oracle

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / "whole-backend"))
from check import unicode_source, control, require, sha  # noqa: E402

FILES = ("lib.rs", "cursor.rs", "unescape.rs")
DERIVE = dict(
    Debug="fmt",
    Clone="clone",
    Eq="assert_fields_are_eq",
    PartialEq="eq",
    PartialOrd="partial_cmp",
    Ord="cmp",
)
FIELDS = "kind first last symbol value params receiver file start end parent ordinal offset size bindings captures branches lifetimes patterns loans macro_calls edges fingerprint".split()
RECORD = struct.Struct("<" + "I" * len(FIELDS))
RESPONSE = 16 + 257 * RECORD.size + 4
OUTPUT = ROOT / "runs/lexer-source"
ENV = {
    k: v
    for k, v in os.environ.items()
    if not k.startswith(("GPU_", "RUSTC_GPU_", "LEXER_", "RUSTC_WRAPPER"))
}
INVALID = {
    "loan": (8, "E0499"),
    "shared": (9, "E0502"),
    "import": (6, "E0433"),
    "obligation": (7, "E0277"),
}


def write(path, payload):
    with path.open("x") as f:
        json.dump(payload, f, indent=2, default=str)


def inputs(path):
    return [(path / f).read_bytes() for f in FILES]


def decode(raw, data):
    """Render device token locations, ordinals and derive tags as paths after timing."""
    error, tokens, count = struct.unpack_from("<QII", raw)
    require(
        count <= 256 and len(raw) == RESPONSE and raw[-4:] == bytes(4), "output framing"
    )
    joined = b"".join(data)
    owners = []
    for i in range(1, count + 1):
        row = dict(zip(FIELDS, RECORD.unpack_from(raw, 16 + i * RECORD.size)))
        kind = row["kind"]
        file = row["file"]
        offset, size = row["offset"], row["size"]
        symbol = joined[offset : offset + size].decode()
        require(row["parent"] < i and row["start"] < row["end"] <= len(data[file]), row)
        root = "" if file == 0 else Path(FILES[file]).stem + "::"
        if row["parent"]:
            root = owners[row["parent"] - 1]["path"] + "::"
        if kind in (4, 5):
            root += f"{{impl#{row['ordinal']}}}::"
        if kind == 3:
            symbol = f"{{closure#{row['ordinal']}}}"
        derive = symbol if kind == 5 else None
        name = DERIVE[derive] if derive else symbol
        row.update(
            kind=["", "Fn", "Const", "Closure", "AssocFn", "AssocFn"][kind],
            file=FILES[file],
            name=name,
            derive=derive,
            path=root + name,
        )
        owners.append(row)
    failure = None
    if error != 2**64 - 1:
        at = error >> 32
        for file, source in zip(FILES, data):
            if at < len(source):
                break
            at -= len(source)
        failure = dict(reason=error & 0xFFFFFFFF, file=file, offset=at)
    return dict(tokens=tokens, owners=owners, error=failure, body_count=count)


def compare(stock, observed):
    fields = ("kind", "file", "start", "end", "path", "derive")

    def key(r):
        return tuple(r[field] for field in fields)

    expected = Counter(map(key, stock))
    found = Counter(map(key, observed))
    require(
        expected == found,
        (
            list((expected - found).elements())[:8],
            list((found - expected).elements())[:8],
        ),
    )
    return len(stock)


def variants(root, source):
    marker = "let mut chars = literal_text.chars();"
    controls = {
        "original": None,
        "change": ("lib.rs", "'\\u{2029}'", "'\\u{202a}'"),
        "branch": (
            "unescape.rs",
            "fn is_ascii(x: u32) -> bool {",
            "fn is_ascii(x: u32) -> bool { if x == 0 { return true; }",
        ),
        "capture": (
            "unescape.rs",
            "literal_text.len() - chars.as_str().len(), err",
            "literal_text.len(), err",
        ),
        "derive": (
            "unescape.rs",
            "#[derive(Debug, Clone, Copy)]",
            "#[derive(Clone, Copy)]",
        ),
        "new": None,
        "loan": (
            "unescape.rs",
            marker,
            marker
            + " let held = &mut chars; let second = &mut chars; held.next(); second.next();",
        ),
        "shared": (
            "unescape.rs",
            marker,
            marker
            + " let held = &chars; let second = &mut chars; held.as_str(); second.next();",
        ),
        "import": ("cursor.rs", "use std::str::Chars;", "use missing::str::Chars;"),
        "obligation": (
            "unescape.rs",
            "#[derive(Debug, Clone, Copy)]",
            "#[derive(Debug, Copy)]",
        ),
    }
    for case, change in controls.items():
        folder = root / case
        target = folder / "src"
        target.mkdir(parents=True)
        for file in FILES:
            shutil.copyfile(source / file, target / file)
        if change:
            file, old, new = change
            path = target / file
            text = path.read_text()
            require(old in text, (case, old))
            path.write_text(text.replace(old, new, 1))
        if case == "new":
            with (target / "lib.rs").open("a") as out:
                out.write(
                    "\npub fn shifted(x: u32) -> u32 { let f = |z| z + x; f(3) }\n"
                )
        yield case, folder


def launch(mode, folder, repeats, *, trace=False, output=OUTPUT, response=RESPONSE):
    cpu = mode.startswith("cpu")
    cmd = [
        output / ("cpu" if cpu else "gpu"),
        folder / "src",
        folder / (mode + ".bin"),
        str(repeats),
    ]
    env = ENV.copy()
    if mode in ("parallel", "cpu-indexed"):
        env["LEXER_PARALLEL"] = "1"
    if trace:
        cmd = [
            "nsys",
            "profile",
            "--sample=none",
            "--trace=cuda",
            "--cpuctxsw=none",
            "--export=sqlite",
            "-o",
            folder / "trace",
            *cmd,
        ]
    start = clock()
    result = subprocess.run(cmd, cwd=folder, env=env, capture_output=True, timeout=90)
    end = clock()
    (folder / (mode + ".log")).write_bytes(result.stdout + result.stderr)
    require(result.returncode == 0, result.stderr[-1400:])
    if trace:
        return
    rows = [list(map(int, s.split())) for s in result.stdout.splitlines()]
    require(
        len(rows) == repeats
        and all(
            r[0] == j
            and r[4] == sum(map(len, inputs(folder / "src"))) + 16
            and r[5] == response
            for j, r in enumerate(rows)
        ),
        rows,
    )
    return dict(
        rows=rows,
        process_ns=end - start,
        setup_ns=rows[0][1],
        median_ns=median(r[3] for r in rows[1:]),
        with_io_ns=median(r[2] + r[3] for r in rows[1:]),
    )


def stock(folder, label, command, *, fail=False):
    begin = clock()
    result = subprocess.run(
        command, cwd=folder, env=ENV, capture_output=True, timeout=90
    )
    elapsed = clock() - begin
    (folder / (label + ".out")).write_bytes(result.stdout)
    (folder / (label + ".err")).write_bytes(result.stderr)
    write(
        folder / (label + ".json"),
        dict(command=command, elapsed_ns=elapsed, status=result.returncode),
    )
    require(result.returncode == (1 if fail else 0), result.stderr[-1800:])
    return result, elapsed


def compare_stock(case, folder, xid, raw):
    src = folder / "src/lib.rs"
    lib = folder / "librustc_lexer.rlib"
    res, elapsed = stock(
        folder,
        "reference",
        [
            control.RUSTC,
            "--edition=2018",
            "--crate-name=rustc_lexer",
            "--crate-type=rlib",
            "-O",
            "--cap-lints=allow",
            src,
            "--extern",
            f"unicode_xid={xid}",
            "--error-format=json",
            "-o",
            lib,
        ],
        fail=case in INVALID,
    )
    result = dict(reference_rlib_attempt_ns=elapsed)
    if case in INVALID:
        reason, code = INVALID[case]
        err = raw["error"]
        errors = [json.loads(line) for line in res.stderr.splitlines()]
        spans = [
            dict(file=Path(s["file_name"]).name, offset=s["byte_start"])
            for d in errors
            if d.get("level") == "error" and (d.get("code") or {}).get("code") == code
            for s in d["spans"]
            if s["is_primary"]
        ]
        require(
            err and err["reason"] == reason and spans and not lib.exists(),
            (case, err, spans),
        )
        result.update(
            code=code,
            stock_primary=spans,
            position_matches=dict(file=err["file"], offset=err["offset"]) in spans,
        )
        return result
    expected = oracle.inventory(control.RUSTC, src, xid, folder)
    write(folder / "stock.json", expected)
    result["matched_paths_and_spans"] = compare(expected, raw["owners"])
    client = folder / "client.rs"
    extra = "assert_eq!(rustc_lexer::shifted(7),10);" if case == "new" else ""
    client.write_text(
        r"""fn main(){
        println!("{} {} {}",rustc_lexer::first_token("rust").len,
        rustc_lexer::is_whitespace('\u{2029}'), rustc_lexer::is_whitespace('\u{202a}'));
        """
        + extra
        + "}\n"
    )
    _, result["stock_client_ns"] = stock(
        folder,
        "client",
        [
            control.RUSTC,
            "--edition=2018",
            client,
            "--extern",
            f"rustc_lexer={lib}",
            "-L",
            f"dependency={xid.parent}",
            "-o",
            folder / "caller",
        ],
    )
    res, _ = stock(folder, "call", [folder / "caller"])
    result["stock_stdout"] = res.stdout.decode().strip()
    require(
        result["stock_stdout"]
        == ("4 false true" if case == "change" else "4 true false"),
        result,
    )
    return result


def profile(root, mode, *, output=OUTPUT, response=RESPONSE, extra=0, reference="cpu"):
    folder = root / ("trace-" + mode)
    original = root / "original"
    shutil.copytree(original / "src", folder / "src")
    launch(mode, folder, 4, trace=True, output=output, response=response)
    require(
        (folder / (mode + ".bin")).read_bytes() == (original / (reference + ".bin")).read_bytes(),
        "trace changed result",
    )
    with sqlite3.connect(folder / "trace.sqlite") as db:
        db.row_factory = sqlite3.Row

        def events(table, fields):
            return [
                dict(row)
                for row in db.execute(
                    f"select start,end,globalPid,contextId,streamId,{fields} from CUPTI_ACTIVITY_KIND_{table} order by start"
                )
            ]

        kernels = events(
            "KERNEL",
            "(select value from StringIds where id=demangledName) name,gridX,blockX,registersPerThread",
        )
        copies = events("MEMCPY", "copyKind,bytes")
        clears = events("MEMSET", "bytes")
    write(folder / "timeline.json", dict(kernels=kernels, copies=copies, clears=clears))
    require(
        len(
            {
                (e["globalPid"], e["contextId"], e["streamId"])
                for e in kernels + copies + clears
            }
        )
        == 1,
        "unexpected streams",
    )
    request = sum(map(len, inputs(folder / "src"))) + 16
    require(
        [(e["copyKind"], e["bytes"]) for e in copies]
        == [(1, request), (2, response)] * 4,
        copies,
    )
    width = (18 if mode == "parallel" else 17) + extra
    require(len(kernels) == width * 4, len(kernels))
    for k in range(4):
        require(
            copies[2 * k]["end"]
            <= kernels[k * width]["start"]
            < kernels[(k + 1) * width - 1]["end"]
            <= copies[2 * k + 1]["start"],
            "transfers",
        )
    stages = []
    for i in range(width):
        series = kernels[i::width]
        require(len({e["name"] for e in series}) == 1, "kernel order")
        stages.append(
            dict(
                name=series[0]["name"],
                median_ns=median(e["end"] - e["start"] for e in series[1:]),
            )
        )
    print(mode, sorted(stages, key=lambda x: -x["median_ns"])[:3])
    return stages


def experiment():
    root = Path(tempfile.mkdtemp(dir=ROOT / "runs", prefix="lexer-source-"))
    print(root)
    identity = control.preflight()
    allowed = os.sched_getaffinity(0)
    capacity = {
        i: int(Path(f"/sys/devices/system/cpu/cpu{i}/cpu_capacity").read_text())
        for i in allowed
    }
    core = max(capacity, key=capacity.get)
    identity.update(cpu_capacity=capacity, worker_core=core)
    write(root / "identity.json", identity)
    source = unicode_source("rustc_lexer", "0.1.0").parent
    modes = ["cpu", "cpu-indexed", "gpu", "parallel"]
    rng = random.Random(171)
    observed = {}
    folders = dict(variants(root, source))
    os.sched_setaffinity(0, {core})
    for case, folder in folders.items():
        data = inputs(folder / "src")
        groups = []
        for group in range(4 if case == "original" else 1):
            trial = folder if not group else root / f"trial-{group}"
            if group:
                shutil.copytree(folder / "src", trial / "src")
            rng.shuffle(modes)
            timings = {
                mode: launch(mode, trial, 21 if case == "original" else 3)
                for mode in modes
            }
            require(
                all(
                    (trial / (m + ".bin")).read_bytes()
                    == (folder / "cpu.bin").read_bytes()
                    for m in modes
                ),
                case,
            )
            groups.append(timings)
        raw = (folder / "cpu.bin").read_bytes()
        decoded = decode(raw, data)
        require(bool(decoded["error"]) == (case in INVALID), decoded["error"])
        write(folder / "inventory.json", decoded)
        observed[case] = dict(
            sha256={name: sha(content) for name, content in zip(FILES, data)},
            response_sha256=sha(raw),
            groups=groups,
            body_count=decoded["body_count"],
            tokens=decoded["tokens"],
            error=decoded["error"],
            branches=sum(r["branches"] for r in decoded["owners"]),
            captures=sum(r["captures"] for r in decoded["owners"]),
        )
        if case == "original":
            require(decoded["body_count"] == 74, decoded["body_count"])
            observed[case]["warm_us"] = {
                m: median(g[m]["median_ns"] for g in groups[1:]) / 1000 for m in modes
            }
            observed[case]["paired_vs_parallel"] = {
                m: median(
                    g[m]["median_ns"] / g["parallel"]["median_ns"] for g in groups[1:]
                )
                for m in modes
            }
            print("warm us", observed[case]["warm_us"])
        else:
            require(
                observed[case]["response_sha256"]
                != observed["original"]["response_sha256"],
                case,
            )
    require(observed["branch"]["branches"] > observed["original"]["branches"], "branch")
    require(
        observed["capture"]["captures"] < observed["original"]["captures"], "capture"
    )
    traces = {mode: profile(root, mode) for mode in ("gpu", "parallel")}
    os.sched_setaffinity(0, allowed)
    # Finish every worker before obtaining any answers from the Rust compiler.
    xid = root / "libunicode_xid.rlib"
    stock(
        root,
        "xid",
        [
            control.RUSTC,
            "--edition=2015",
            "--crate-name=unicode_xid",
            "--crate-type=lib",
            "-O",
            "-Cembed-bitcode=no",
            "--cfg",
            'feature="default"',
            unicode_source("unicode-xid", "0.2.6"),
            "-o",
            xid,
        ],
    )
    for case, folder in folders.items():
        require(
            {f: sha((folder / "src" / f).read_bytes()) for f in FILES}
            == observed[case]["sha256"],
            case,
        )
        raw = json.loads((folder / "inventory.json").read_text())
        ref = compare_stock(case, folder, xid, raw)
        observed[case]["comparison"] = ref
        print(case, ref)
    write(
        root / "results.json",
        dict(
            cases=observed,
            profiles=traces,
            inputs=[
                "three source files in fixed order",
                "four byte offsets",
                "built-in release cfg and derive rules",
            ],
            workers={m: sha((OUTPUT / m).read_bytes()) for m in ("cpu", "gpu")},
            admission=dict(
                stage="syntax inventory and partial local binding graph",
                first_failure="no expanded, resolved expression trees for device typing",
                original_blocked=observed["original"]["body_count"],
                typed=0,
                host_query_packets=0,
                device_artifacts=0,
                publication_ns=None,
            ),
        ),
    )


if __name__ == "__main__":
    experiment()
