"""Fresh Cargo and isolated SRC4 trials for the Unicode table compiler."""

import argparse
from contextlib import ExitStack, contextmanager
from itertools import count
import json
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

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / "candidates"
graphs = SimpleNamespace(**runpy.run_path(str(BASE / "graph-parallel/run.py")))
g = graphs.graph
u = SimpleNamespace(**runpy.run_path(str(BASE / "source-unicode/check_unicode.py")))
require = g.require
MODES = ("cpu", "cpu-indexed", "serial", "parallel")
CPU = MODES[:2]
INDEXED = ("cpu-indexed", "parallel")
CASES = ("original", "edited")


def scratch(dev, n):
    """Logical index bytes before arena alignment and unrelated allocations."""
    return 4 * (4 * n + 1) + (8 * ((n + 255) // 256) if dev == "gpu" else 0)


def snapshot():
    return dict(
        time_ns=g.clock(),
        load=os.getloadavg(),
        affinity=sorted(os.sched_getaffinity(0)),
        gpu=g.c.output(
            "nvidia-smi",
            "--query-gpu=timestamp,utilization.gpu,clocks.sm,temperature.gpu,power.draw",
            "--format=csv",
        ),
    )


@contextmanager
def worker(root, report, label, mode, *, cargo=False, trace=False):
    dev = "cpu" if mode in CPU else "gpu"
    srv = (
        g.service(root, report, label, dev)
        if cargo
        else g.worker.Service(
            root / label,
            slots=1,
            executable=g.c.ROOT / "runs/graph-resident" / dev,
            warm=True,
            trace=trace,
        )
    )
    if mode in INDEXED:
        srv.settings["GPU_PARALLEL_TABLES"] = "1"
    with srv:
        if mode in CPU:
            require(
                not re.search(
                    "cuda|nvidia", Path(f"/proc/{srv.pid}/maps").read_text(), re.I
                ),
                label,
            )
        yield srv
    log = (srv.path / "stderr").read_text()
    markers = re.findall(
        r"^(CPU|GPU) tables bytes=(\d+) scratch=(\d+) witness=(\d+) nonce=(\d+)$",
        log,
        re.M,
    )
    expected = (
        sum(r["magic"] == "34435253" for r in srv.rows()) if mode in INDEXED else 0
    )
    require(
        len(markers) == expected
        and (
            mode not in INDEXED
            or {int(m[-1]) for m in markers}
            == {r["nonce"] for r in srv.rows() if r["magic"] == "34435253"}
        )
        and all(
            tag == dev.upper()
            and int(n) > 0
            and witness == "0"
            and int(size) == scratch(dev, int(n))
            for tag, n, size, witness, _ in markers
        ),
        (label, markers, expected),
    )
    report["services"][label] = dict(
        mode=mode,
        sha=srv.digest,
        service=srv.stats,
        markers=[
            dict(bytes=int(n), scratch=int(s), witness=int(w), nonce=int(v))
            for _, n, s, w, v in markers
        ],
    )


def summary(groups, task):
    medians = {mode: median(r[mode][task] for r in groups) for mode in groups[0]}
    best = min(CPU, key=medians.get)
    return dict(
        median=medians,
        best_cpu=best,
        parallel_speedup={
            mode: median(r[mode][task] / r["parallel"][task] for r in groups)
            for mode in medians
            if mode != "parallel"
        },
    )


def stock_consumer(root, case, mode, archive, src):
    expected, arrays = u.tables(src)
    folder = root / "consumer" / case / mode
    folder.mkdir(parents=True)
    lib = Path(shutil.copyfile(archive, folder / archive.name))
    # Check every Unicode scalar, a generic caller and rejection of the wrong type.
    result = u.library.consumer(lib, u.CLIENT, expected)
    u.verify_trait(lib)
    if mode != "stock":
        result["elf"] = u.inspect(lib, arrays)
    result["table_bytes"] = {k: len(v) for k, v in arrays.items()}
    return result


def cargo_check(root, report, case, mode, row, src, inspect):
    folder = root / "attempts" / row["tag"]
    release = root / "targets" / row["tag"] / "release"
    (artifact,) = [
        e
        for e in map(json.loads, (folder / "cargo.out").read_text().splitlines())
        if e["reason"] == "compiler-artifact" and e["target"]["name"] == g.XID
    ]
    (archive,) = (release / "deps").glob("libunicode_xid-*.rlib")
    require(
        Path(artifact["target"]["src_path"]) == src
        and str(archive) in artifact["filenames"],
        row["tag"],
    )
    for marker, changed in (("¡", True), ("ª", False)):
        g.g.corpus.check_output(
            release / "compiler", [marker], 3 if (case == "edited") == changed else 1
        )
    if inspect:
        report["consumers"][case][mode] = stock_consumer(root, case, mode, archive, src)
    if mode == "stock":
        return
    receipt = g.load(folder / "unicode_xid.json")
    raw = u.raw(src, u.TEMPLATE, receipt["scope"].encode())
    obj = u.reference.member(archive)
    require(
        g.checksum(raw) == receipt["request"] and g.checksum(obj) == receipt["product"],
        receipt,
    )
    dest = root / case
    if not dest.exists():
        dest.mkdir()
        (dest / "request").write_bytes(raw)
        (dest / "member.o").write_bytes(obj)
    require(
        raw == (dest / "request").read_bytes()
        and obj == (dest / "member.o").read_bytes(),
        folder,
    )
    event = row["physical"][g.XID]
    row["xid_us"] = event["complete"] - event["begin"]


def cargo(root, report, inputs, rounds, cold):
    phase = "cold" if cold else "steady"
    rng = random.Random(169 + int(cold))
    groups = report[phase] = {case: [] for case in CASES}
    with ExitStack() as stack:
        services = (
            {}
            if cold
            else {
                m: stack.enter_context(
                    worker(root, report, phase + "-" + m, m, cargo=True)
                )
                for m in MODES
            }
        )
        for i in range(rounds + 1):
            report["load"][phase + str(i)] = snapshot()
            for case in rng.sample(CASES, len(CASES)):
                work, src = inputs[case]
                rows = {}
                for mode in rng.sample((*MODES, "stock"), len(MODES) + 1):
                    tag = f"{phase}-{i}-{case}-{mode}"
                    with ExitStack() as one:
                        srv = services.get(mode)
                        if cold and mode != "stock":
                            srv = one.enter_context(
                                worker(root, report, tag, mode, cargo=True)
                            )
                        row = rows[mode] = g.build(
                            root,
                            report,
                            srv,
                            tag,
                            graph_id=i * 2 + 1 + CASES.index(case),
                            project=work,
                        )
                        start = srv.start if cold and srv else row["start_ns"]
                        row.update(
                            charge_start_ns=start,
                            wall_ns=row["cargo_exit_ns"] - start,
                            through_close_ns=row["end_ns"] - start,
                        )
                    cargo_check(root, report, case, mode, row, src, not cold and i == 0)
                g.parity([rows[m] for m in MODES])
                groups[case].append(rows)
                g.write(root / f"{phase}-{case}-{i}.json", rows)
    for case, rows in groups.items():
        stats = summary(rows[1:], "wall_ns")
        report["medians"][phase + "-" + case] = stats
        print(phase, case, "Cargo wall ns", stats, flush=True)


def variants(root, inputs):
    """Separate reduced token count at fixed byte length from physically shorter input."""
    src = inputs["original"][1]
    result = {k: v[1] for k, v in inputs.items()}
    for key in ("padded", "short"):
        target = shutil.copytree(src.parent, root / key)
        table = target / "tables.rs"
        text = table.read_text()
        for name in ("Start", "Continue"):
            start = text.index("static XID_" + name + "_table:")
            end = text.index("];", start)
            lines = text[start:end].splitlines(keepends=True)
            indices = [
                i for i, line in enumerate(lines) if line.lstrip().startswith("('")
            ]
            for i in indices[len(indices) // 16 :]:
                lines[i] = "//" + lines[i][2:] if key == "padded" else ""
            text = text[:start] + "".join(lines) + text[end:]
        table.write_text(text)
        result[key] = target / "lib.rs"
    return result


def request(srv, src, folder, count):
    expected = (folder / "request").read_bytes()
    env = dict(g.g.check.env_for(srv.path), **srv.env, GPU_SSA_MASK="31")
    start = g.clock()
    raw = u.raw(src, u.TEMPLATE, expected[24:56])
    packed = g.clock()
    reply = subprocess.check_output([g.worker.CLIENT], input=raw, env=env, timeout=30)
    end = g.clock()
    require(
        raw == expected
        and reply.startswith(b"\x7fELF")
        and reply[-16:] == u.model.digest(raw) + u.model.digest(reply[:-16]),
        folder,
    )
    path = folder / "reply"
    if not path.exists():
        path.write_bytes(reply)
    require(path.read_bytes() == reply, folder)
    event = srv.completed(count)[-1]
    require(
        event["flags"] == 248
        and event["request"] == g.checksum(raw)
        and event["upload"] == len(raw)
        and event["object"] == g.checksum(reply[:-16])
        and event["elf"] == len(reply) - 16,
        event,
    )
    return dict(
        service_us=event["complete"] - event["begin"],
        pack_ns=packed - start,
        wall_ns=end - start,
        physical=event,
    )


def timeline(srv, mode, samples, cases):
    middle = (
        "countTiles prefixTiles indexTokens resolveIndexed lowerBodies lowerRows"
        if mode == "parallel"
        else "resolve_modules lower_bundle"
    ).split()
    names = [
        "frame",
        "lex_files",
        *middle,
        "optimize",
        "summaries",
        "transform",
        "lower_memory",
        "plan",
        "write_object",
        "publish",
    ]
    with sqlite3.connect(f"file:{srv.path}/device.sqlite?mode=ro", uri=True) as db:
        ops = db.execute("""SELECT value,gridX,blockX,k.start,k.end,k.contextId,k.streamId,k.globalPid
            FROM CUPTI_ACTIVITY_KIND_KERNEL k JOIN StringIds ON shortName=id ORDER BY k.start""").fetchall()
        copies = db.execute("""SELECT copyKind,bytes,start,end,contextId,streamId FROM CUPTI_ACTIVITY_KIND_MEMCPY
            ORDER BY start""").fetchall()
    g.write(
        srv.path / "timeline.json",
        dict(
            kernels=ops,
            copies=copies,
            digest=g.p.wrapper.digest(srv.path / "device.nsys-rep"),
        ),
    )
    require(
        [k[0] for k in ops] == names * len(samples) and len({k[5:] for k in ops}) == 1,
        ops[:50],
    )
    require(len(copies) == len(samples), copies)
    for i, sample in enumerate(samples):
        group = ops[i * len(names) : (i + 1) * len(names)]
        upload = copies[i]
        require(
            upload[:2] == (1, cases[sample["case"]]["bytes"])
            and upload[3] <= group[0][3]
            and upload[4:] == group[0][5:7]
            and (not i or ops[i * len(names) - 1][4] <= upload[2]),
            (i, upload, group[0]),
        )
        sample["kernels_us"] = {k[0]: (k[4] - k[3]) / 1000 for k in group}
        sample["table_us"] = sum(sample["kernels_us"][k] for k in middle)
        sample["kernel_union_us"] = g.union_duration((k[3], k[4]) for k in group) / 1000
        sample["launches"] = [k[:3] for k in group]
    for case, data in cases.items():
        selected = [s for s in samples if s["case"] == case and s["round"]]
        data[mode + "_trace"] = dict(
            table_us=median(s["table_us"] for s in selected),
            kernel_union_us=median(s["kernel_union_us"] for s in selected),
            kernels_us={k: median(s["kernels_us"][k] for s in selected) for k in names},
            launches=selected[0]["launches"],
        )


def direct(root, report, sources, rounds):
    full = (root / "original/request").read_bytes()
    cases = report["cases"] = {}
    for name, src in sources.items():
        path = root / name / "request"
        if name not in CASES:
            path.write_bytes(u.raw(src, u.TEMPLATE, full[24:56]))
        data = path.read_bytes()
        cases[name] = dict(
            bytes=len(data), request=g.checksum(data), scope=data[24:56].decode()
        )
    require(cases["short"]["bytes"] < len(full) == cases["padded"]["bytes"], cases)
    rng = random.Random(169)
    groups = report["direct"] = []
    with ExitStack() as stack:
        services = {
            m: stack.enter_context(worker(root, report, "direct-" + m, m))
            for m in MODES
        }
        for i in range(rounds + 1):
            report["load"]["direct" + str(i)] = snapshot()
            group = {}
            for j, case in enumerate(rng.sample(list(sources), len(sources))):
                group[case] = {
                    m: request(
                        services[m],
                        sources[case],
                        root / case,
                        i * len(sources) + j + 1,
                    )
                    for m in rng.sample(MODES, len(MODES))
                }
            groups.append(group)
    for name, data in cases.items():
        obj = (root / name / "reply").read_bytes()[:-16]
        if name in CASES:
            require(obj == (root / name / "member.o").read_bytes(), name)
        trials = [r[name] for r in groups[1:]]
        data.update(
            object=g.checksum(obj),
            elf_bytes=len(obj),
            service_us=summary(trials, "service_us"),
            wall_ns=summary(trials, "wall_ns"),
        )
        print(name, data, flush=True)
    report["traces"] = {}
    for mode in ("serial", "parallel"):
        samples = report["traces"][mode] = []
        with worker(root, report, "nsys-" + mode, mode, trace=True) as srv:
            for i, group in enumerate(groups):
                for case in group:
                    row = request(srv, sources[case], root / case, len(samples) + 1)
                    samples.append(dict(row, case=case, round=i))
        timeline(srv, mode, samples, cases)
    return full


def eight(root, report):
    sys.path.insert(0, str(BASE / "graph-parallel"))
    cpus = sorted(os.sched_getaffinity(0))
    require(len(cpus) >= 8, "needs eight CPUs")
    try:
        os.sched_setaffinity(0, cpus[:8])
        modes = ("stock", "cpu", "cpu-indexed", "live", "indexed")
        return graphs.run_width(root, report, count(1), 8, modes, False)
    finally:
        os.sched_setaffinity(0, cpus)


def main(smoke):
    sys.path.insert(0, str(HERE))
    import controls

    root, report = g.prepare(False)
    report.update(
        services={},
        medians={},
        consumers={k: {} for k in CASES},
        load={"begin": snapshot()},
        smoke=smoke,
        excluded_warmups=1,
    )
    src = g.g.check.unicode_source("unicode-xid", "0.2.6")
    (private,) = graphs.private_unicode(root, 1)
    project = shutil.copytree(root / "project", root / "edited-project")
    graphs.patch_unicode(project, root, private)
    inputs = dict(
        original=(root / "project", src), edited=(project, private / "src/lib.rs")
    )
    rounds = 1 if smoke else 3
    if not smoke:
        cargo(root, report, inputs, rounds, True)
    cargo(root, report, inputs, rounds, False)
    require(
        report["consumers"]["original"]["stock"]["output"]
        != report["consumers"]["edited"]["stock"]["output"],
        "ineffective Unicode edit",
    )
    g.write(root / "cargo.json", report)
    raw = direct(root, report, variants(root, inputs), rounds)
    report["load"]["end"] = snapshot()
    g.write(root / "measurements.json", report)
    report["controls"] = controls.run(g, root, report, raw)
    if not smoke:
        g.write(root / "single.json", report)
        report["eight"] = eight(root, report)
        report["load"]["after_eight"] = snapshot()
    g.write(root / "results.json", report)
    print(root / "results.json", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument(
        "--graph",
        action="store_true",
        help="full Cargo and isolated SRC4 comparison (default)",
    )
    mode.add_argument(
        "--smoke",
        action="store_true",
        help="steady warmup plus one group, including trace checks",
    )
    main(cli.parse_args().smoke)
