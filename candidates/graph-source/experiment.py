"""Measure four raw crates through executable publication. Keep Cargo a separate control."""

from collections import Counter
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
from statistics import median
import subprocess
import sys
import tempfile
from time import monotonic_ns as clock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-source"))
import run as raw  # noqa: E402

ROOT = raw.ROOT
OUT = ROOT / "runs" / HERE.name
POOL = {5, 6, 7, 8, 15, 16, 17, 18}
require, write, sha = raw.require, raw.write, raw.sha
DEVICES = ("cpu", "gpu")
FILES = (
    "lexer/lib.rs",
    "lexer/cursor.rs",
    "lexer/unescape.rs",
    "unicode/lib.rs",
    "unicode/tables.rs",
    "unicode/tests.rs",
    "unicode/slice.tmpl",
    "bias.rs",
    "main.rs",
)
CASES = ("original", "unicode", "bias", "lexer", "caller", "negate", "rename", "mixed")
ARGS = [
    "",
    "a",
    "a; xy + _β",
    "ª µ º",
    "漢字\t世界 123x",
    "r#ident 32.4 /* α */ v",
    'fn λ() { let s = "abc"; } // hello',
    "x + y /* nested /* comment */ */ λλ ;\n" * 512,
]


def replace(path, before, after):
    text = path.read_text()
    require(text.count(before) == 1, (path, before))
    path.write_text(text.replace(before, after))


def sources(root):
    lib = raw.unicode_source("rustc_lexer", "0.1.0")
    xid = raw.unicode_source("unicode-xid", "0.2.6")
    source = root / "inputs"
    originals = [
        *(lib.parent / x for x in raw.FILES),
        *(xid.parent / x for x in ("lib.rs", "tables.rs", "tests.rs")),
        HERE.parent / "source-unicode/slice.tmpl",
        ROOT / "benchmarks/bench-input/src/lib.rs",
        ROOT / "benchmarks/compiler/src/main.rs",
    ]
    for path, src in zip(FILES, originals, strict=True):
        dst = source / "original" / path
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    for case in (*CASES[1:], "missing", "bad_bias", "bad_lexer", "bad_unicode"):
        dst = source / case
        shutil.copytree(source / "original", dst)
        if case in ("unicode", "mixed"):
            # Change only the start predicate, preserving the continue table.
            p = dst / "unicode/tables.rs"
            a, b = p.read_text().split("static XID_Start_table:")
            old = r"('\u{aa}', '\u{aa}')"
            require(b.count(old) == 1, case)
            p.write_text(
                a + "static XID_Start_table:" + b.replace(old, r"('\u{ab}', '\u{ab}')")
            )
        if case in ("bias", "mixed"):
            replace(dst / "bias.rs", "= 1;", f"= {65536 + secrets.randbelow(999999)};")
        if case in ("lexer", "mixed"):
            replace(dst / "lexer/lib.rs", "';' => Semi,", "';' => Ident,")
        if case == "caller":
            replace(dst / "main.rs", "::Ident)", "::Whitespace)")
        if case == "negate":
            replace(dst / "main.rs", " == ", " != ")
        if case == "rename":
            for name in ("input", "value", "token"):
                p = dst / "main.rs"
                p.write_text(
                    re.sub(
                        r"\b" + name + r"\b", name + secrets.token_hex(4), p.read_text()
                    )
                )
        if case == "missing":
            replace(dst / "main.rs", "::Ident)", "::Missing)")
        if case == "bad_bias":
            replace(dst / "bias.rs", "= 1;", "= 4294967296;")
        if case == "bad_lexer":
            replace(dst / "lexer/lib.rs", "';' => Semi,", "';' => true,")
        if case == "bad_unicode":
            replace(dst / "unicode/lib.rs", "pub trait UnicodeXID", "pub trait Other")
    return source


def guards(where, env):
    guard = where / "no-rustc"
    guard.write_text('#!/bin/sh\ntouch "' + str(where / "forbidden") + '"\nexit 113\n')
    guard.chmod(0o700)
    env.update(
        RUSTC=str(guard),
        RUSTC_GPU_BACKEND=str(guard),
        RUSTC_WRAPPER=str(guard),
        RUSTC_WORKSPACE_WRAPPER=str(guard),
        GPU_WHOLE_SOCKET=str(where / "forbidden"),
    )
    return [
        "strace",
        "-f",
        "-e",
        "trace=execve,execveat,open,openat,connect",
        "-s",
        "512",
        "-o",
        where / "events.log",
    ]


def check_guard(where, folders, rounds):
    lines = (where / "events.log").read_text().splitlines()
    calls = [x for x in lines if re.search(r"\bexecve(at)?\(", x)]
    require(
        len(calls) == 1
        and str(OUT / "gpu") in calls[0]
        and not (where / "forbidden").exists(),
        calls,
    )
    blocked = [
        x
        for x in lines
        if re.search(r"\.qin|\.rmeta|\.rlib|rustc_driver|no-rustc|forbidden", x)
    ]
    require(not blocked, blocked[:2])
    expected = Counter(
        {str(folder / path): rounds for folder in folders for path in FILES}
    )
    opened = Counter()
    for line in lines:
        match = re.search(r'\bopen(?:at)?\([^"]*"([^"]+)"', line)
        if not match or "O_WRONLY" in line:
            continue
        path = match[1]
        if path in expected:
            opened[path] += 1
        else:
            require(
                path.startswith(
                    (
                        "/usr/",
                        "/lib/",
                        "/sys/",
                        "/proc/",
                        "/dev/",
                        "/etc/",
                        "/nix/store/",
                        "/run/",
                    )
                )
                or "/.nv/" in path,
                path,
            )
    require(expected == opened, opened)
    return dict(processes=len(calls), source_opens=sum(opened.values()))


def overlap(rows):
    events = sorted(
        (r[k], delta) for r in rows for k, delta in (("start", 1), ("end", -1))
    )
    last = active = peak = union = shared = 0
    for t, delta in events:
        if active:
            union += t - last
        if active > 1:
            shared += t - last
        active += delta
        peak = max(active, peak)
        last = t
    return dict(peak=peak, union_ns=union, overlap_ns=shared)


def profile(where, width, rounds, *, mapped=False):
    with sqlite3.connect(where / "trace.sqlite") as db:
        db.row_factory = sqlite3.Row

        def events(table, extra):
            return [
                dict(row)
                for row in db.execute(
                    f"select start,end,globalPid,contextId,streamId,graphNodeId,{extra} from CUPTI_ACTIVITY_KIND_{table} order by start"
                )
            ]

        kernels = events(
            "KERNEL",
            "(select value from StringIds where id=demangledName) name,gridX,blockX",
        )
        # Nsight omits empty activity tables for a kernel-only graph.
        has_copies = db.execute(
            "select 1 from sqlite_master where name='CUPTI_ACTIVITY_KIND_MEMCPY'"
        ).fetchone()
        copies = events("MEMCPY", "copyKind,bytes") if has_copies else []
        clears = events("MEMSET", "bytes")
    log = dict(kernels=kernels, copies=copies, clears=clears)
    if mapped:
        log["link_edges"] = delivery_edges(where)
        require(log["link_edges"] == width, "missing captured delivery edge")
    write(where / "timeline.json", log)
    return timeline(**log, width=width, rounds=rounds, mapped=mapped)


def delivery_edges(where):
    return (
        (where / "stderr")
        .read_bytes()
        .splitlines()
        .count(b"verified graph link_program -> deliver")
    )


def timeline(kernels, copies, clears, width, rounds, *, mapped=False, link_edges=0):
    all_events = kernels + copies + clears
    require(len({(r["globalPid"], r["contextId"]) for r in all_events}) == 1, "context")
    graphs = {r["graphNodeId"] >> 32 for r in all_events}
    require(len(graphs) == width and 0 not in graphs, graphs)
    durations = {}
    windows = [[] for _ in range(rounds)]
    reset_overlap_ns = []
    delivery_overlap_ns = []
    shape = {"source_graph::ingest": 133508, "source_graph::deliver": 115776}
    for graph in graphs:
        subset = [r for r in all_events if r["graphNodeId"] >> 32 == graph]
        if mapped:
            require(not copies, "unexpected DMA")
            transfers = [r for r in subset if r.get("name", "").split("(")[0] in shape]
            require(
                [(r["name"].split("(")[0], r["blockX"], r["gridX"]) for r in transfers]
                == [(k, 128, (n + 511) // 512) for k, n in shape.items()] * rounds,
                "mapped transfer geometry",
            )
        else:
            transfers = [r for r in subset if "copyKind" in r]
            require(
                [(r["copyKind"], r["bytes"]) for r in transfers]
                == [(1, 133508), (2, 115776)] * rounds,
                transfers,
            )
        boundaries = {r["graphNodeId"] for r in transfers}
        require(len(boundaries) == 2, "transfer nodes changed")
        nodes = [r for r in subset if r["graphNodeId"] not in boundaries]
        require(len(nodes) + len(transfers) == len(subset), "aliased transfer node")
        require(
            Counter(x["graphNodeId"] for x in nodes)
            == dict.fromkeys({x["graphNodeId"] for x in nodes}, rounds),
            "missing node",
        )
        for i in range(rounds):
            a, b = transfers[2 * i : 2 * i + 2]
            require(a["start"] < a["end"] <= b["start"] < b["end"], "transfer order")
            windows[i].append((a["start"], a["end"], b["start"], b["end"]))
            batch = [
                r for r in nodes if a["start"] <= r["start"] < r["end"] <= b["end"]
            ]
            require(len(batch) * rounds == len(nodes), "graph ordering")
            # The first clear initializes Product, disjoint from the Request
            # written by ingest. Nsight can report the two intervals overlapping.
            # Keep all compiler kernels and other clears strictly after ingest.
            reset = [r for r in batch if r.get("bytes") == 115776]
            require(len(reset) == 1, "product reset")
            first = reset[0]
            require(
                all(r["start"] >= a["end"] or (mapped and r is first) for r in batch)
                and first["end"] <= min(r["start"] for r in batch if "name" in r),
                "compiler before inputs ready",
            )
            reset_overlap_ns.append(
                max(0, min(a["end"], first["end"]) - first["start"])
            )
            # A profiling timestamp is not a dependency edge. Only allow a
            # reported linker tail on the delivery stream after checking the
            # captured default dependency on every graph in this process.
            links = [
                r
                for r in batch
                if r.get("name", "").startswith("source_graph::link_program(")
            ]
            require(len(links) == 1, "link count")
            link = links[0]
            require(
                all(r["end"] <= b["start"] for r in batch if r is not link)
                and link["start"] < b["start"]
                and (
                    link["end"] <= b["start"]
                    or (
                        mapped
                        and link_edges == width
                        and link["streamId"] == b["streamId"]
                    )
                ),
                "delivery before link",
            )
            delivery_overlap_ns.append(max(0, link["end"] - b["start"]))
            names = [r["name"].split("(")[0] for r in batch if "name" in r]
            require(
                len(names) == 50
                and names[-1] == "source_graph::link_program"
                and {
                    "flow::sharedBodies",
                    "graph_tables::lowerRows",
                    "source_graph::relink",
                    "constants::export_literal",
                    "flow::artifact",
                }
                <= set(names),
                names,
            )
            if i:
                for r in batch:
                    if "name" in r:
                        durations.setdefault(r["name"].split("(")[0], []).append(
                            r["end"] - r["start"]
                        )
    bodies = [r for r in kernels if r["name"].startswith("flow::sharedBodies(")]
    require(len(bodies) == rounds * width, "body kernel count")
    schedule = []
    last = 0
    for window in windows:
        start, loaded, done, end = zip(*window)
        require(last <= min(start), "overlapping client barriers")
        last = max(end)
        schedule.append(
            dict(
                spread_ns=max(start) - min(start),
                active_ns=max(end) - min(start),
                started_before_result=sum(t < min(done) for t in start),
                loaded_before_result=sum(t <= min(done) for t in loaded),
                ingress_ns=median(b - a for a, b in zip(start, loaded)),
                egress_ns=median(b - a for a, b in zip(done, end)),
            )
        )
    return dict(
        delivery_overlap_ns=delivery_overlap_ns,
        reset_overlap_ns=reset_overlap_ns,
        schedule=schedule,
        graphs=len(graphs),
        copies=len(copies),
        kernels=len(kernels),
        activity=overlap(kernels),
        bodies=overlap(bodies),
        warm_ns={k: median(v) for k, v in durations.items()},
    )


def run(
    root,
    source,
    label,
    mode,
    cases,
    rounds=3,
    *,
    trace=False,
    trap=False,
    fail=False,
    mapped=False,
):
    where = root / label
    folders = [where / str(i) for i in range(len(cases))]
    for folder, case in zip(folders, cases, strict=True):
        shutil.copytree(source / case, folder)
    env = raw.ENV.copy()
    env.pop("GRAPH_AUDIT_DELIVERY", None)
    prefix = guards(where, env) if trap else []
    if trace and mapped:
        env["GRAPH_AUDIT_DELIVERY"] = "1"
    if trace:
        prefix = [
            "nsys",
            "profile",
            "--sample=none",
            "--trace=cuda",
            "--cuda-graph-trace=node",
            "--cpuctxsw=none",
            "--export=sqlite",
            "-o",
            where / "trace",
        ]
    cmd = [*prefix, OUT / mode, str(rounds)]
    if trap:
        cmd.append("--rotate")
    cmd.extend(folders)
    start = clock()
    # The outer recipe bounds all workers. Use a blocking wait so teardown
    # through process exit excludes the Python timed wait polling interval.
    res = subprocess.run(cmd, cwd=where, env=env, capture_output=True)
    end = clock()
    (where / "stdout").write_bytes(res.stdout)
    (where / "stderr").write_bytes(res.stderr)
    write(
        where / "command.json",
        dict(cmd=cmd, start=start, end=end, status=res.returncode),
    )
    if fail:
        require(
            res.returncode == 2 and b"rejection xid=" in res.stderr, (where, res.stderr)
        )
        require(not list(folders[0].glob("program-*")), where)
        if len(folders) > 1:
            for i in range(rounds):
                sibling = folders[1] / f"program-{i}"
                require(
                    sibling.read_bytes()
                    == (root / "valid-cpu/0/program-0").read_bytes(),
                    sibling,
                )
        return res.stderr.decode()
    require(res.returncode == 0, (where, res.stderr[-1000:]))
    rows = [
        list(map(int, s.split()))
        for s in res.stdout.splitlines()
        if re.fullmatch(rb"\d+( \d+){14}", s)
    ]
    require(len(rows) == len(cases) * rounds, (where, len(rows)))
    output = {}
    intervals = []
    for i in range(rounds):
        group = sorted(r for r in rows if r[1] == i)
        require([r[0] for r in group] == list(range(len(cases))), group)
        for r in group:
            case = cases[(r[0] + i) % len(cases)] if trap else cases[r[0]]
            path = folders[r[0]] / f"program-{i}"
            data = path.read_bytes()
            require(
                start <= r[2] <= r[3] <= r[4] <= r[5] <= end
                and len(data) == r[6]
                and r[7:9] == [74, 74]
                and r[9] > 0
                and r[13] == 11
                and r[14] >= 2
                and data[:4] == b"\x7fELF"
                and os.access(path, os.X_OK),
                r,
            )
            require(output.setdefault(case, sha(data)) == sha(data), path)
        begin = min(r[2] for r in group)
        done = max(r[5] for r in group)
        intervals.append(
            dict(
                load_ns=median(r[3] - r[2] for r in group),
                compile_ns=median(r[4] - r[3] for r in group),
                publish_ns=median(r[5] - r[4] for r in group),
                wall_ns=done - begin,
            )
        )
        if not i:
            cold = done - start
    return dict(
        hashes=output,
        lexer_words=next(r[9] for r in rows if r[:2] == [0, 0]),
        rounds=intervals,
        cold_ns=cold,
        warm_ns=median(r["wall_ns"] for r in intervals[1:]),
        teardown_ns=end - done,
        resources=res.stderr.decode().splitlines()[0],
        trace=profile(where, len(cases), rounds, mapped=mapped) if trace else None,
        trap=check_guard(where, folders, rounds) if trap else None,
    )


def execute(exe, args):
    start = clock()
    # The outer recipe bounds execution. Do not charge timed waitpid polling.
    r = subprocess.run([exe, *args], capture_output=True)
    elapsed = clock() - start
    require(
        r.returncode == 0 and re.fullmatch(rb"\d+\n", r.stdout) and not r.stderr,
        (exe, r),
    )
    return dict(result=int(r.stdout), wall_ns=elapsed)


def reference(root, source):
    from concurrent.futures import ThreadPoolExecutor

    def build(case):
        src = source / case
        out = root / "stock" / case
        out.mkdir(parents=True)
        for name, path, edition, imports in (
            ("unicode_xid", "unicode/lib.rs", 2015, ()),
            ("bench_input", "bias.rs", 2021, ()),
            ("rustc_lexer", "lexer/lib.rs", 2018, ("unicode_xid",)),
            ("compiler", "main.rs", 2021, ("rustc_lexer", "bench_input")),
        ):
            cmd = [
                raw.control.RUSTC,
                "--edition",
                str(edition),
                "--crate-name",
                name,
                "--crate-type",
                "bin" if name == "compiler" else "rlib",
                "--cap-lints=allow",
                "-O",
                "-Ccodegen-units=16",
                "-Cembed-bitcode=no",
                "-L",
                out,
                src / path,
            ]
            for dep in imports:
                cmd += ["--extern", f"{dep}={out}/lib{dep}.rlib"]
            raw.stock(out, name, cmd)
        return out / "compiler"

    with ThreadPoolExecutor(max_workers=2) as pool:
        return dict(zip(CASES, pool.map(build, CASES), strict=True))


def cargo(root, width, group):
    # Fresh output directories, frozen manifests, same stock toolchain and CPU set.
    where = root / f"cargo-{width}-{group}"
    where.mkdir()
    cmd = [
        "cargo",
        "build",
        "--frozen",
        "--release",
        "-p",
        "compiler",
        "-j8",
        "--message-format=json",
    ]
    env = dict(raw.ENV, RUSTC=str(raw.control.RUSTC), CARGO_INCREMENTAL="0")
    targets = [where / str(i) for i in range(width)]
    processes = []
    start = clock()
    for i, folder in enumerate(targets):
        with (
            (where / f"{i}.log").open("xb") as log,
            (where / f"{i}.err").open("xb") as err,
        ):
            processes.append(
                subprocess.Popen(
                    cmd,
                    cwd=ROOT / "benchmarks",
                    env=dict(env, CARGO_TARGET_DIR=str(folder)),
                    stdout=log,
                    stderr=err,
                )
            )
    # The outer recipe owns the watchdog. wait(timeout) uses polling on
    # Python 3.13, which adds up to 50 ms to a fresh Cargo observation.
    codes = [p.wait() for p in processes]
    elapsed = clock() - start
    require(codes == [0] * width, (where, codes))
    for i, target in enumerate(targets):
        events = [
            json.loads(line) for line in (where / f"{i}.log").read_text().splitlines()
        ]
        units = [r for r in events if r["reason"] == "compiler-artifact"]
        require(
            len(units) == 4
            and all(not u["fresh"] for u in units)
            and {u["target"]["name"] for u in units}
            == {"compiler", "rustc_lexer", "unicode_xid", "bench_input"},
            where,
        )
        require(
            execute(target / "release/compiler", [ARGS[-1]])["result"]
            == execute(root / "stock/original/compiler", [ARGS[-1]])["result"],
            target,
        )
    return dict(cmd=cmd, wall_ns=elapsed, status=codes, targets=targets)


def validate(root, stock, expected):
    rows = {}
    start = clock()
    for i, case in enumerate(CASES):
        binaries = dict(
            stock=stock[case],
            **{dev: root / f"valid-{dev}" / str(i) / "program-0" for dev in DEVICES},
        )
        for dev in DEVICES:
            require(sha(binaries[dev].read_bytes()) == expected[case], case)
        samples = []
        for arg in ARGS:
            trial = {name: execute(path, [arg]) for name, path in binaries.items()}
            require(len({t["result"] for t in trial.values()}) == 1, (case, trial))
            samples.append(trial)
        rows[case] = samples
    for case in CASES[1:]:
        changed = any(
            a["stock"]["result"] != b["stock"]["result"]
            for a, b in zip(rows["original"], rows[case], strict=True)
        )
        require(
            changed == (case != "rename")
            and changed == (expected[case] != expected["original"]),
            case,
        )
    return dict(arguments=ARGS, cases=rows, elapsed_ns=clock() - start)


def main(*, mapped=False):
    os.sched_setaffinity(0, POOL)
    require(os.sched_getaffinity(0) == POOL, "affinity")
    root = Path(tempfile.mkdtemp(prefix=OUT.name + "-", dir=OUT.parent))
    print(root)
    identity = raw.control.preflight()
    workers = {mode: sha((OUT / mode).read_bytes()) for mode in DEVICES}
    write(
        root / "identity.json", dict(**identity, workers=workers, affinity=sorted(POOL))
    )
    source = sources(root)
    report = dict(valid={}, invalid={}, timings={}, traces={})
    valid = report["valid"]
    for mode in DEVICES:
        valid[mode] = run(root, source, "valid-" + mode, mode, CASES)
        report["invalid"][mode] = {
            case: run(
                root, source, f"{case}-{mode}", mode, [case, "original"], fail=True
            )
            for case in ("missing", "bad_bias", "bad_lexer", "bad_unicode")
        }
    expected = valid["cpu"]["hashes"]
    require(expected == valid["gpu"]["hashes"], valid)
    print("equal products", expected["original"])
    guard = run(root, source, "guard", "gpu", CASES, rounds=len(CASES), trap=True)
    require(guard["hashes"] == expected, "trapped outputs")
    report["guard"] = guard
    for width in (1, 8):
        cases = CASES[:width]
        traced = run(
            root, source, f"nsys-{width}", "gpu", cases, trace=True, mapped=mapped
        )
        require(traced["hashes"] == {k: expected[k] for k in cases}, "traced outputs")
        report["traces"][width] = traced
        print("CUDA", width, traced["trace"]["bodies"])
    stock = reference(root, source)
    report["validation"] = validate(root, stock, expected)
    print("matched stock", len(stock) * len(ARGS))
    for width in (1, 8):
        # Identical original sources for all timed graphs. Distinct directories,
        # independent slots, no cached artifacts. Heterogeneous edits above.
        pairs = []
        for group in range(6):
            row = {}
            for dev in DEVICES[:: (-1 if group % 2 else 1)]:
                row[dev] = run(
                    root,
                    source,
                    f"timed-{width}-{group}-{dev}",
                    dev,
                    ["original"] * width,
                    rounds=13,
                )
                require(row[dev]["hashes"] == {"original": expected["original"]}, dev)
            row["gpu_speedup"] = row["cpu"]["warm_ns"] / row["gpu"]["warm_ns"]
            pairs.append(row)
        fresh = [cargo(root, width, i) for i in range(3)]
        summary = {
            dev: {
                key: median(p[dev][key] for p in pairs)
                for key in ("cold_ns", "warm_ns", "teardown_ns")
            }
            for dev in DEVICES
        }
        summary["paired_speedup"] = median(p["gpu_speedup"] for p in pairs)
        summary["cargo_ns"] = median(p["wall_ns"] for p in fresh)
        print(width, summary)
        report["timings"][width] = dict(pairs=pairs, pristine=fresh, summary=summary)
    require(
        identity == raw.control.preflight()
        and all(sha((OUT / k).read_bytes()) == v for k, v in workers.items()),
        "input drift",
    )
    write(root / "results.json", report)
    print(root / "results.json")
    return root


if __name__ == "__main__":
    main()
