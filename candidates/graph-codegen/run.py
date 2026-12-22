"""Fresh four-unit builds plus an isolated crossed archive/consumer experiment."""

from collections import Counter
from contextlib import ExitStack
from itertools import count
import os
from pathlib import Path
import random
import re
import runpy
import shutil
import sqlite3
from statistics import median
import subprocess
import sys
from types import SimpleNamespace
from time import monotonic_ns as clock

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE / "graph-resident"))
g = SimpleNamespace(**runpy.run_path(str(BASE / "graph-resident/run.py")))
sys.path.insert(0, str(BASE / "program-hot"))
from sample import build_sampler, sample  # noqa: E402
import probes  # noqa: E402

require = g.require
digest = g.p.wrapper.digest
runs = g.c.ROOT / "runs"
workers = runs / "graph-codegen"
modes = ("stock", "prior", "cpu", "gpu")
frozen = "fn main() { let answer = 42; }"
cases = {
    "startup": "",
    "frozen": frozen,
    "scaled": (frozen + " ") * 2048,
    "unicode": "fn ωμέγα() { let café42 = αβ; } " * 1024,
    "mixed": '// Δ\n 0x7f_u8 fn αβ_01() { let μ = r#"abc"#; /* foo */ }' * 120,
}
SEED = 172


def service(root, report, label, dev, trace=False):
    revision = g.worker.sha(f"graph-codegen/{g.c.worker_sources()}".encode())
    srv = g.worker.Service(
        root / label,
        slots=2,
        large=True,
        executable=workers / dev,
        warm=True,
        trace=trace,
        experiment_version=revision,
    )
    srv.client = workers / "client"
    require(g.c.output(srv.client, "--version") == revision, revision)
    srv.settings.update(
        LPB_ATTEMPTS=str(root / "attempts"), LEXER_LOCKED="1", **report["runtime"]
    )
    srv.pie = True
    return srv


def program(root, row):
    path = root / "targets" / row["tag"] / "release/compiler"
    require(digest(path) == row["binary"], path)
    return path


def build(root, report, servers, smoke):
    ids = count(100)
    rng = random.Random(SEED)
    groups = report["cargo"] = []
    for i, order in enumerate([modes] if smoke else balanced(rng, modes)):
        rows = {}
        for m in order:
            rows[m] = g.build(
                root, report, servers.get(m), f"build-{i}-{m}", graph_id=next(ids)
            )
            program(root, rows[m])
        g.parity([rows["cpu"], rows["gpu"]])
        require(rows["prior"]["binary"] != rows["gpu"]["binary"], "unchanged binary")
        require(
            rows["prior"]["lexer_payload"] != rows["gpu"]["lexer_payload"],
            "unchanged library",
        )
        groups.append(rows)
    controls = report["controls"] = {}
    for case in ("edit", "panic"):
        src = shutil.copytree(root / "project", root / case)
        if case == "edit":
            (src / "bench-input/src/lib.rs").write_text("pub const BIAS: u32 = 9;\n")
        else:
            main = src / "compiler/src/main.rs"
            text = main.read_text()
            require(text.count("let value =") == 1, main)
            main.write_text(
                text.replace("let value =", probes.CLEANUP + "\nlet value =")
            )
        for m in ("stock", "cpu", "gpu"):
            tag = f"check-{case}-{m}"
            controls[tag] = g.build(
                root,
                report,
                servers.get(m),
                tag,
                graph_id=next(ids),
                project=src,
                bias=9 if case == "edit" else 1,
                cleanup=case == "panic",
            )
            require(controls[tag]["binary"] != groups[0][m]["binary"], tag)
        g.parity(
            [controls["check-" + case + "-cpu"], controls["check-" + case + "-gpu"]]
        )
    return groups[-1]


def run(exe, text):
    begin = clock()
    res = subprocess.run([exe, text], env={}, capture_output=True, timeout=10)
    elapsed = clock() - begin
    require(res.returncode == 0 and not res.stderr, (exe, res.stderr[:300]))
    return elapsed, res.stdout


def cross(root, report, servers, rows, expected):
    # Recompile the same consumer with identical GNU runtime and linker for every cell.
    # This excludes library production, Cargo and the custom PIE linker.
    template = g.load(root / "attempts" / rows["gpu"]["tag"] / "compiler.json")
    result = report["isolated"] = {}
    paths = {}
    for lib in ("stock", "prior", "gpu"):
        deps = program(root, rows[lib]).parent / "deps"
        for client in ("stock", "prior", "gpu", "cpu"):
            cell = lib + "-" + client
            folder = root / "cross" / cell
            folder.mkdir(parents=True)
            args = [
                s.replace("/" + rows["gpu"]["tag"] + "/", "/" + rows[lib]["tag"] + "/")
                for s in template["args"]
            ]
            args[args.index("--out-dir") + 1] = str(folder)
            libs = [
                Path(s.split("=", 1)[1])
                for s in args
                if s.startswith(("bench_input=", "rustc_lexer="))
            ]
            require(len(libs) == 2 and all(p.parent == deps for p in libs), libs)
            env = g.p.cargo.delivery.build_env(folder)
            command = [g.c.RUSTC, *args]
            if client != "stock":
                srv = servers[client]
                srv.check_identity()
                n = len(srv.rows())
                command = [g.p.FORK, *args, "--sysroot", g.c.SYSROOT]
                env.update(
                    g.p.program_env(getattr(srv, "client", g.worker.CLIENT)), **srv.env
                )
            start = clock()
            res = subprocess.run(
                command, cwd=template["cwd"], env=env, capture_output=True, timeout=90
            )
            elapsed = clock() - start
            (folder / "err").write_bytes(res.stderr)
            require(not res.returncode, (cell, res.stderr[-1500:]))
            (exe,) = [p for p in folder.glob("compiler-*") if not p.suffix]
            log = res.stderr.decode()
            item = result[cell] = dict(
                binary=digest(exe),
                command=command,
                archives={p.name: digest(p) for p in libs},
                compile_ns=elapsed,
                panic=probes.panic(folder, exe),
            )
            if client != "stock":
                event = srv.completed(n + 1)[-1]
                receipts = [
                    g.worker.fields(line[4:])
                    for line in log.splitlines()
                    if line.startswith("GPU receipt ")
                ]
                g.worker.verify([event], log, receipts, expected_flags=248)
                require(event["magic"] == "37555047", event)
                item["physical"] = event
            else:
                require("GPU receipt" not in log, cell)
            for k, v in cases.items():
                require(run(exe, v)[1] == expected[k], (cell, k))
            paths[cell] = exe
        require(result[lib + "-gpu"]["binary"] == result[lib + "-cpu"]["binary"], lib)
    return paths


def balanced(rng, names):
    pairs = []
    for _ in range(5):
        row = rng.sample(names, len(names))
        pairs.extend([row, row[::-1]])
    rng.shuffle(pairs)
    return [rng.sample(names, len(names)), *pairs]


def paired(groups, names, field, ref):
    rng = random.Random(SEED)
    result = {}
    require(
        len(groups) == 11 and all(set(g) == set(names) for g in groups),
        "incomplete pairing",
    )
    for mode in names:
        for other in names:
            if other != mode:
                require(
                    sum(list(a).index(mode) < list(a).index(other) for a in groups[1:])
                    == 5,
                    "unbalanced",
                )
        samples = [field(g[mode]) for g in groups[1:]]
        ratios = [field(g[mode]) / field(g[ref]) for g in groups[1:]]
        resampled = sorted(median(rng.choices(ratios, k=10)) for _ in range(10000))
        result[mode] = dict(
            median_ms=median(samples) / 1e6,
            ratio=median(ratios),
            reference=ref,
            ci95=[resampled[249], resampled[-250]],
            ratios=ratios,
        )
    return result


def runtime(root, report, paths, expected):
    # Fresh process per invocation. Separate empty/startup, fixed, scaled and Unicode.
    # Rotate through all ten independently built binaries for each Cargo arm.
    previous = os.sched_getaffinity(0)
    try:
        os.sched_setaffinity(0, {6})
        report["affinity"] = sorted(os.sched_getaffinity(0))
        rng = random.Random(SEED + 1)
        for label, names in (
            ("cargo_runtime", modes),
            ("isolated_runtime", list(paths)),
        ):
            result = report[label] = {}
            for case, text in cases.items():
                samples = []
                for i, order in enumerate(balanced(rng, names)):
                    group = {}
                    for key in order:
                        exe = (
                            program(root, report["cargo"][i][key])
                            if label == "cargo_runtime"
                            else paths[key]
                        )
                        times = []
                        for _ in range(5):
                            ns, stdout = run(exe, text)
                            require(stdout == expected[case], (key, case, stdout))
                            times.append(ns)
                        group[key] = times
                    samples.append(group)
                ref = "stock" if label == "cargo_runtime" else "stock-stock"
                result[case] = dict(
                    samples=samples, vs_stock=paired(samples, names, median, ref)
                )
                if label == "cargo_runtime":
                    result[case]["vs_prior"] = paired(samples, names, median, "prior")[
                        "gpu"
                    ]
                if case == "scaled":
                    print(
                        label,
                        {
                            m: round(v["median_ms"], 3)
                            for m, v in result[case]["vs_stock"].items()
                        },
                    )
        so = build_sampler(root)
        profiles = report["profiles"] = {}
        for name in ("stock-stock", "prior-prior", "gpu-gpu", "stock-gpu", "gpu-stock"):
            profiles[name] = sample(
                paths[name], so, cases["scaled"], expected["scaled"], 60
            )
            require(
                profiles[name]["sha256"] == report["isolated"][name]["binary"], name
            )
    finally:
        os.sched_setaffinity(0, previous)


def text_section(path):
    table = g.c.output("readelf", "-SW", path)
    (section,) = re.findall(r"\]\s+\.text\s+PROGBITS\s+\w+\s+(\w+)\s+(\w+)\s", table)
    return tuple(int(k, 16) for k in section)


def library_shape(root, row):
    """Private frames follow a fixed MOVZ/SUB/STR prologue."""
    path = root / "attempts" / row["tag"] / "native.o"
    offset, size = text_section(path)
    code = path.read_bytes()[offset : offset + size]
    symbols = g.c.output("readelf", "-Ws", path)
    frames = {}
    for symbol in symbols.splitlines():
        parts = symbol.split()
        if len(parts) != 8 or parts[3] != "FUNC" or parts[6] != "1":
            continue
        start = int(parts[1], 16)
        if code[start + 4 : start + 12] != bytes.fromhex("ff6330cbfe0300f9"):
            continue
        word = int.from_bytes(code[start : start + 4], "little")
        require(word & 0xFFE0001F == 0xD2800010, parts)
        frames[parts[-1]] = (word >> 5) & 65535
    require("gpu_advance_token" in frames, path)
    return dict(text_bytes=size, frames=frames, frame_sum=sum(frames.values()))


def shape(exe):
    """Count all named direct BL sites in GNU-linked diagnostic executables."""
    asm = subprocess.check_output(["objdump", "-d", exe], text=True)
    label = ""
    edges = Counter()
    for line in asm.splitlines():
        if match := re.match(r"^([0-9a-f]+) <(.+)>:$", line):
            label = match[2]
        if match := re.search(r"\sbl\s+[0-9a-f]+ <(.+)>", line):
            require(label, line)
            edges[label, match[1]] += 1
    _, text = text_section(exe)
    relevant = [
        (a, b, n)
        for (a, b), n in sorted(edges.items())
        if any(k in a or k in b for k in ("8compiler", "11rustc_lexer", "gpu_"))
    ]
    require(relevant and text > 0, exe)
    return dict(
        binary_bytes=exe.stat().st_size,
        text_bytes=text,
        static_direct_pairs=len(edges),
        static_bl_sites=sum(edges.values()),
        relevant_pairs=len(relevant),
        relevant_sites=sum(e[-1] for e in relevant),
        relevant=relevant,
    )


def profile(root, report, ref):
    with service(root, report, "profile-codegen", "gpu", True) as srv:
        row = g.build(root, report, srv, "profile-codegen", graph_id=900)
        g.parity([ref, row])
    with sqlite3.connect(f"file:{srv.path}/device.sqlite?mode=ro", uri=True) as db:
        ops = db.execute("""SELECT value,gridX,blockX,k.start,k.end,k.contextId,k.streamId,k.globalPid
            FROM CUPTI_ACTIVITY_KIND_KERNEL k JOIN StringIds ON shortName=id ORDER BY k.start""").fetchall()
        copies = db.execute("""SELECT copyKind,bytes,start,end,contextId,streamId FROM CUPTI_ACTIVITY_KIND_MEMCPY
            ORDER BY start""").fetchall()
    names = [v[0] for v in ops]
    require(
        len({v[-1] for v in ops}) == 1
        and all(
            names.count(s) == 1 for s in ("inlineCalls", "inlineGraph", "lower_wide")
        ),
        names,
    )
    require(
        names.index("optimizeIterator")
        < names.index("inlineCalls")
        < names.index("inlineGraph")
        < names.index("simplify")
        < names.index("lower_wide"),
        names,
    )
    report["trace"] = dict(kernels=ops, copies=copies, row=row, pid=srv.pid)
    print(
        "traced us",
        [
            (k[0], (k[4] - k[3]) / 1000)
            for k in ops
            if k[0] in ("optimizeIterator", "inlineGraph", "inlineCalls", "lower_wide")
        ],
    )


def main():
    root, report = g.prepare(False)
    report.update(
        seed=SEED,
        inputs=cases,
        workers={k: digest(workers / k) for k in ("cpu", "gpu", "client")},
    )
    require(
        (workers / "workers.sha256").read_text()
        == "".join(f"{h}  {k}\n" for k, h in report["workers"].items()),
        "stale worker",
    )
    with ExitStack() as stack:
        prior = g.service(root, report, "prior", "gpu")
        prior.settings["GPU_WHOLE_LARGE"] = "1"
        servers = {"prior": stack.enter_context(prior)}
        for dev in ("cpu", "gpu"):
            servers[dev] = stack.enter_context(service(root, report, dev, dev))
        rows = build(root, report, servers, False)
        expected = {
            k: run(program(root, rows["stock"]), v)[1] for k, v in cases.items()
        }
        require(
            expected["scaled"] == b"30721\n" and expected["frozen"] == b"16\n", expected
        )
        report["expected"] = {k: v.decode() for k, v in expected.items()}
        g.write(root / "builds.json", report)
        paths = cross(root, report, servers, rows, expected)
    report["services"] = {}
    for name, srv in servers.items():
        events = srv.rows()
        log = (srv.path / "stderr").read_text()
        dev = "cpu" if name == "cpu" else "gpu"
        counters = g.worker.counter_rows(log, dev, events)
        nonces = [
            int(g.worker.fields(line[4:])["nonce"])
            for line in log.splitlines()
            if line.startswith(dev.upper() + " ssa ")
        ]
        index = dict(zip(nonces, counters, strict=True))
        for group in report["cargo"]:
            item = group[name]
            physical = item["physical"]["compiler"]
            receipt = index[physical["nonce"]]
            require(receipt["request"] == int(physical["request"], 16), physical)
            require(bool(receipt["inlined"]) == (name != "prior"), receipt)
            item["counters"] = receipt
        report["services"][name] = dict(
            identity=srv.digest, version=srv.version, stats=srv.stats, counters=index
        )
    report["build_ratios"] = paired(
        report["cargo"], modes, lambda r: r["total_ns"], "stock"
    )
    report["build_vs_cpu"] = paired(
        report["cargo"], modes, lambda r: r["total_ns"], "cpu"
    )["gpu"]
    report["libraries"] = {
        k: library_shape(root, rows[k]) for k in ("prior", "cpu", "gpu")
    }
    for key, path in paths.items():
        report["isolated"][key]["code"] = shape(path)
    g.write(root / "crossed.json", report)
    runtime(root, report, paths, expected)
    g.write(root / "runtimes.json", report)
    profile(root, report, rows["gpu"])
    require(
        g.c.inputs() == {k: g.load(root / "identity.json")[k] for k in g.c.inputs()},
        "compiler changed",
    )
    g.write(root / "results.json", report)
    print(root)


if __name__ == "__main__":
    main()
