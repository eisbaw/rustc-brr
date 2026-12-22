"""One to eight independent four-unit Cargo builds sharing one worker."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, nullcontext
from itertools import count
import json
import os
from pathlib import Path
import random
import re
import runpy
import select
import shutil
from statistics import median
import subprocess
import sys
import threading
from time import monotonic_ns as clock
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
MODULE = HERE.parents[1] / "candidates/graph-resident"
sys.path.insert(0, str(MODULE))
graph = SimpleNamespace(**runpy.run_path(str(MODULE / "run.py")))
require, write, load = graph.require, graph.write, graph.load
XID, BIAS, LEX, BIN = graph.UNITS
MODES = ("stock", "cpu", "serial", "live", "grouped")
WIDTHS = (1, 4, 8)


def worker(root, config, label, mode, trace=False):
    if mode == "stock":
        return nullcontext(None)
    srv = graph.worker.Service(
        root / label,
        slots=1 if mode == "serial" else 4,
        executable=graph.c.ROOT
        / ("runs/graph-streams" if mode == "streams" else "runs/graph-resident")
        / ("cpu" if mode in ("cpu", "cpu-indexed", "cpu-native") else "gpu"),
        warm=True,
        trace=trace,
        experiment_version=graph.c.worker_sources() if config["development"] else None,
    )
    srv.settings.update(
        LPB_ATTEMPTS=str(root / "attempts"), LEXER_LOCKED="1", **config["runtime"]
    )
    if mode == "grouped":
        srv.settings["GPU_GRAPH_GROUP_US"] = "2000"
    if mode in ("indexed", "cpu-indexed"):
        srv.settings["GPU_PARALLEL_TABLES"] = "1"
    srv.pie = True
    if mode in ("native", "cpu-native"):
        import native

        return native.service(graph, root, config, label, mode, base=srv)
    return srv


def launch(item, srv, gate, command):
    # Redirect before the gate to avoid pipe back-pressure and Python readers
    # contending with the builds. wait4 measures each Cargo process family.
    with (
        (item.folder / "cargo.out").open("xb") as stdout,
        (item.folder / "cargo.err").open("xb") as stderr,
    ):
        gate.wait()
        start = clock()
        with graph.subject(srv, 2, item.id) if srv else nullcontext():
            opened = clock()
            with subprocess.Popen(
                command, cwd=item.work, env=item.env, stdout=stdout, stderr=stderr
            ) as proc:
                fd = os.pidfd_open(proc.pid)
                try:
                    if not select.select([fd], [], [], 120)[0]:
                        proc.kill()
                        raise TimeoutError(item.folder)
                    _, status, usage = os.wait4(proc.pid, 0)
                    proc.returncode = os.waitstatus_to_exitcode(status)
                finally:
                    os.close(fd)
            end = clock()
        closed = clock()
    return proc, dict(
        tag=item.folder.name,
        graph_id=item.id,
        maxrss_kib=usage.ru_maxrss,
        user_s=usage.ru_utime,
        system_s=usage.ru_stime,
        start_ns=start,
        open_ns=opened - start,
        cargo_ns=end - opened,
        cargo_exit_ns=end,
        close_ns=closed - end,
        end_ns=closed,
        total_ns=closed - start,
    )


def bind(item, row, srv, by_nonce):
    folder = item.folder
    deps = [load(folder / (n + ".json")) for n in (XID, BIAS)]
    # Path dependencies use the private workspace. Registry sources are
    # read-only and Cargo invokes rustc from their own crate directories.
    require(deps[1]["cwd"] == str(item.work), folder)
    for unit in deps:
        require(unit["graph_id"] == item.id, folder)
    nonces = [u["nonce"] for u in deps]
    if not item.fail:
        (program_nonce,) = re.findall(
            r"^GPU resident nonce=(\d+) bytes=\d+$",
            (folder / "program.err").read_text(),
            re.M,
        )
        nonces.append(int(program_nonce))
    requests = [by_nonce.pop(n) for n in nonces]
    lib = load(folder / "rustc_lexer.json")
    require(lib["graph_id"] == item.id, folder)
    for unit in (lib, deps[0]):
        (source,) = [Path(arg) for arg in unit["args"] if arg.endswith(".rs")]
        require(source.parent.parent == Path(unit["cwd"]), source)
    if item.unicode:
        require(Path(deps[0]["cwd"]) == item.unicode, (deps[0]["cwd"], item.unicode))
        require(
            requests[0]["request"] == deps[0]["request"]
            and requests[0]["object"] == deps[0]["product"],
            folder,
        )
        row["src4"] = dict(
            request=requests[0]["request"], product=requests[0]["object"]
        )
    if item.fail:
        require(
            [r["request"] for r in requests] == [u["request"] for u in deps], folder
        )
        return
    require(load(folder / "compiler.json")["cwd"] == str(item.work), folder)
    # A shared service can emit the same ELF for every build. Disambiguate
    # with its per-request nonce before the single-graph verifier runs.
    view = SimpleNamespace(log=srv.log, completed=lambda _: requests)
    row.update(policy="resolved", pie=2)
    graph.verify(row, view, folder, item.target, 0, item.bias)
    event = row["physical"][LEX]
    if "sent" in event:
        sent, accepted, received, begin = [
            int(event[k]) for k in ("sent", "accepted", "received", "begin")
        ]
        require(sent <= accepted <= received <= begin, event)
        event["queue_us"] = accepted - sent + begin - received
    row["lexer_arena"] = lib["worker"]["arena_bytes"]
    row["lexer_dispatch_us"] = (
        int(row["physical"][LEX]["begin"]) - lib["accepted_ns"] // 1000
    )


def validate(item, proc, row, srv, by_nonce):
    folder = item.folder
    stderr = (folder / "cargo.err").read_bytes()
    stdout = (folder / "cargo.out").read_bytes()
    artifacts = [
        a
        for a in map(json.loads, stdout.splitlines())
        if a["reason"] == "compiler-artifact"
    ]
    expected = set(graph.UNITS) - ({BIN} if item.fail else set())
    require(
        (proc.returncode != 0) == item.fail
        and len(artifacts) == len(expected)
        and {a["target"]["name"] for a in artifacts if not a["fresh"]} == expected,
        (folder, stderr[-1600:]),
    )
    if item.unicode:
        (actual,) = [
            a["target"]["src_path"] for a in artifacts if a["target"]["name"] == XID
        ]
        require(Path(actual) == item.unicode / "src/lib.rs", actual)
        row["unicode_source"] = actual
    exe = item.target / "release/compiler"
    if item.fail:
        require(
            not exe.exists()
            and not (folder / "compiler.json").exists()
            and not any(
                not f.suffix for f in (item.target / "release/deps").glob("compiler-*")
            )
            and b"whole backend failed" in stderr,
            folder,
        )
        row["rejected"] = True
    else:
        graph.g.outputs(exe, item.bias - 1)
        graph.g.corpus.check_output(exe, ["\u0301"], item.bias)
        row["binary"] = graph.p.wrapper.digest(exe)
        if item.unicode:
            verify_markers(item, exe, row)
    if srv:
        bind(item, row, srv, by_nonce)
    row["bias"] = item.bias
    write(folder / "sample.json", row)


def batch_rows(srv, req):
    keys = {r["nonce"] for r in req if r["magic"] == "34435253"}
    rows = [
        {k: int(v) for k, v in graph.worker.fields(line).items()}
        for line in srv.log.read_text().splitlines()
        if line.startswith("batch ")
    ]
    rows = [r for r in rows if r["nonce"] in keys]
    require(len(rows) == len(keys) and {r["nonce"] for r in rows} == keys, rows)
    for leader in {r["leader"] for r in rows}:
        group = [r for r in rows if r["leader"] == leader]
        require(
            leader in {r["nonce"] for r in group}
            and 1 <= len(group) <= 4
            and {r["size"] for r in group} == {len(group)}
            and {r["index"] for r in group} == set(range(len(group))),
            group,
        )
    return rows


MARKERS = tuple(range(0xA1, 0xA9))


def private_unicode(root, width):
    """One private Unicode source per sibling, held fixed across schedules."""
    source = graph.g.check.unicode_source("unicode-xid", "0.2.6")
    paths = []
    for i, marker in enumerate(MARKERS[:width]):
        path = shutil.copytree(source.parents[1], root / f"n{width}-unicode" / str(i))
        table = path / "src/tables.rs"
        text = table.read_text()
        start = text.index("static XID_Start_table:")
        end = text.index("];", start)
        section = text[start:end]
        pair = r"('\u{aa}', '\u{aa}')"
        require(section.count(pair) == 1, table)
        # Keep the table sorted and the literal width unchanged.
        updated = section.replace(pair, pair.replace("aa", f"{marker:x}"))
        table.write_text(text[:start] + updated + text[end:])
        paths.append(path)
    return paths


def patch_unicode(work, folder, path):
    with (work / "Cargo.toml").open("a") as out:
        out.write(
            f'\n[patch.crates-io]\nunicode-xid = {{ path = "{os.path.relpath(path, work)}" }}\n'
        )
    proc = subprocess.run(
        ["cargo", "update", "--offline", "-p", "unicode-xid"],
        cwd=work,
        env=graph.p.cargo.delivery.build_env(folder / "update-target"),
        capture_output=True,
        timeout=30,
    )
    (folder / "update.err").write_bytes(proc.stderr)
    require(not proc.returncode, (work, proc.stderr[-900:]))


def verify_markers(item, exe, row):
    expected = [item.bias + 2 * (i == item.index) for i in range(len(MARKERS))]
    observed = [int(graph.c.output(exe, chr(marker))) for marker in MARKERS]
    require(observed == expected, (item.folder, observed, expected))
    # The original singleton was replaced, not duplicated.
    graph.g.corpus.check_output(exe, ["\u00aa"], item.bias)
    row["markers"] = observed


def indexed_requests(messages, requests, device):
    physical = [r for r in requests if r["magic"] == "34435253"]
    expected = {r["nonce"]: r["upload"] for r in physical}
    require(len(expected) == len(physical) and 0 not in expected, "invalid table nonce")
    lines = [line for line in messages if " tables bytes=" in line]
    for line in lines:
        marker = re.fullmatch(
            device.upper()
            + r" tables bytes=([1-9]\d*) scratch=([1-9]\d*) witness=0 nonce=(\d+)",
            line,
        )
        require(marker is not None, line)
        size, scratch, nonce = map(int, marker.groups())
        tiles = (size + 255) // 256 if device == "gpu" else 0
        require(
            expected.pop(nonce, None) == 56 + 4 * ((size + 3) // 4)
            and scratch == 16 * size + 4 + 8 * tiles,
            line,
        )
    require(not expected, ("missing table requests", expected))
    return lines


def batch(
    root,
    config,
    ids,
    width,
    mode,
    label,
    srv,
    *,
    variants=None,
    fault=False,
    discovery=None,
):
    preparing = clock()
    if srv:
        require(
            os.sched_getaffinity(srv.pid) == os.sched_getaffinity(0), "worker affinity"
        )
        base = len(srv.rows())
        error = srv.path / "stderr"
        offset = error.stat().st_size
    command = config["command"].copy()
    command[command.index("--jobs") + 1] = str(8 // width)
    items = []
    for i in range(width):
        tag = f"{label}-{i}"
        folder = root / "attempts" / tag
        folder.mkdir()
        target = root / "targets" / tag
        require(not target.exists(), target)
        work = shutil.copytree(root / "project", root / "projects" / tag)
        bias = i + 2 if variants else 1
        if variants:
            patch_unicode(work, folder, variants[i])
            (work / "bench-input/src/lib.rs").write_text(
                f"pub const BIAS: u32 = {bias};\n"
            )
        ident = next(ids)
        fail = fault and i == 0
        env = (
            graph.environment(
                config,
                srv,
                folder,
                target,
                "resolved",
                2,
                ident,
                **({"fault": "changed"} if fail else {}),
            )
            if srv
            else graph.p.cargo.delivery.build_env(target)
        )
        if discovery:
            env.update(
                DISCOVERY_NEXT=env.get("RUSTC_WRAPPER", ""),
                DISCOVERY_RUSTC=env["RUSTC"],
                DISCOVERY_LOG=str(folder),
                **discovery(i),
            )
        items.append(
            SimpleNamespace(
                id=ident,
                index=i,
                unicode=variants[i] if variants else None,
                folder=folder,
                target=target,
                work=work,
                bias=bias,
                fail=fail,
                env=env,
            )
        )
    stamp = []
    gate = threading.Barrier(width, action=lambda: stamp.append(clock()), timeout=15)
    with ThreadPoolExecutor(width) as pool:
        futures = [pool.submit(launch, item, srv, gate, command) for item in items]
        results = [f.result() for f in futures]
    rows = [row for _, row in results]
    end = max(r["end_ns"] for r in rows)
    wall = end - stamp[0]
    sample = dict(
        label=label,
        mode=mode,
        width=width,
        command=command,
        start_ns=stamp[0],
        preparation_ns=stamp[0] - preparing,
        preparation_start_ns=preparing,
        last_cargo_exit_ns=max(r["cargo_exit_ns"] for r in rows),
        end_ns=end,
        total_ns=wall,
        targets_per_s=width * 1e9 / wall,
        targets=rows,
        # Linux ru_maxrss is a high-water mark for one process, not the
        # sum of concurrent processes. Report the worker separately.
        largest_child_kib=max(r["maxrss_kib"] for r in rows),
        gate_skew_ns=max(r["start_ns"] for r in rows) - stamp[0],
    )
    by_nonce = {}
    if srv:
        req = srv.completed(base + width * 3 - int(fault))[base:]
        if srv.settings.get("GPU_PARALLEL_TABLES") == "1":
            messages = error.read_bytes()[offset:].decode().splitlines()
            sample["indexed_requests"] = indexed_requests(
                messages, req, "cpu" if mode.startswith("cpu") else "gpu"
            )
            require(len(sample["indexed_requests"]) == width, (mode, label))
        by_nonce = {r["nonce"]: r for r in req}
        require(len(req) == len(by_nonce), "nonce collision")
        if fault:
            require(
                "stale or absent graph product" in error.read_bytes()[offset:].decode(),
                "wrong failure",
            )
        if mode == "grouped":
            sample["batches"] = batch_rows(srv, req)
        sample.update(
            peak_arena_used=max(r["used"] for r in req),
            max_queue_us=max(r["queue_us"] for r in req),
            median_queue_us=median(r["queue_us"] for r in req),
            slots_used=len({r["slot"] for r in req}),
        )
    for item, (proc, row) in zip(items, results):
        validate(item, proc, row, srv, by_nonce)
    require(not by_nonce, "unclaimed service responses")
    good = [r for r in rows if not r.get("rejected")]
    if srv:
        sample.update(
            peak_lexer_arena=max(r["lexer_arena"] for r in good),
            retained_bytes=sum(int(o["bytes"]) for r in good for o in r["retained"]),
        )
        if not variants:
            graph.parity(rows)
            events = [e for r in rows for e in r["physical"].values()]
            wait = [int(e["queue_us"]) for e in events if "queue_us" in e]
            sample.update(
                max_queue_us=max(wait),
                median_queue_us=median(wait),
                queue_samples=len(wait),
            )
    if variants:
        if srv:
            for field in ("request", "product"):
                require(
                    len({r["src4"][field] for r in rows}) == width,
                    ("shared SRC4", field),
                )
        require(len({r["binary"] for r in good}) == len(good), "shared variant output")
    write(root / (label + ".json"), sample)
    print(label, round(wall / 1e6, 2), "ms", flush=True)
    return sample


def controls(root, report, ids, width, modes):
    """Give each sibling a distinct table and scalar, then reject a failed peer."""
    paths = private_unicode(root, width)
    prefix = f"n{width}-control"
    result = {}
    for mode in modes:
        label = f"{prefix}-{mode}"
        with worker(root, report, label, mode) as srv:
            sample = batch(root, report, ids, width, mode, label, srv, variants=paths)
            result[mode] = sample
            if mode == "stock":
                continue
            for control, actual in zip(result["stock"]["targets"], sample["targets"]):
                require(
                    control["markers"] == actual["markers"]
                    and control["unicode_source"] == actual["unicode_source"],
                    actual["tag"],
                )
            if mode != "cpu":
                for left, right in zip(result["cpu"]["targets"], sample["targets"]):
                    graph.parity([left, right])
                    require(left["src4"] == right["src4"], "variant input mismatch")
            if width > 1 and mode in ("live", "grouped", "streams", "indexed"):
                failure = batch(
                    root,
                    report,
                    ids,
                    width,
                    mode,
                    label + "-failure",
                    srv,
                    variants=paths,
                    fault=True,
                )
                result[mode + "-failure"] = failure
                for left, right in zip(sample["targets"][1:], failure["targets"][1:]):
                    graph.parity([left, right])
    if width > 1:
        # Keep the correct paths and receipt, but replace both products
        # with another sibling's files in an isolated publication copy.
        first, second = result["live"]["targets"][:2]
        probe = root / (prefix + "-swap")
        probe.mkdir()
        deps = probe / "deps"
        deps.mkdir()
        receipt = load(root / "attempts" / first["tag"] / "bench_input.json")
        other = load(root / "attempts" / second["tag"] / "bench_input.json")
        dest = deps / Path(receipt["path"]).name
        receipt["path"] = str(dest)
        write(probe / "bench_input.json", receipt)
        for suffix in (".rlib", ".rmeta"):
            shutil.copyfile(
                Path(other["path"]).with_suffix(suffix), dest.with_suffix(suffix)
            )
        try:
            graph.selected(probe, deps, BIAS, None)
        except RuntimeError as err:
            require(str(err) == "stale archive or metadata for bench_input", str(err))
            result["swapped"] = str(err)
        else:
            raise RuntimeError("crossed publication accepted")
    return result


def profile(root, report, ids, width, mode, reference):
    import trace_graph

    label = f"n{width}-trace-{mode}"
    with worker(root, report, label, mode, trace=True) as srv:
        sample = batch(root, report, ids, width, mode, label, srv)
    graph.parity([reference, *sample["targets"]])
    measures = trace_graph.measure(sample, trace_graph.records(srv))
    profile_tools = runpy.run_path(str(HERE.parent / "graph-streams/kernel_time.py"))
    measures["units"] = profile_tools["by_unit"](measures["jobs"], measures["kernels"])
    activity = profile_tools["activity"](srv.path / "device.sqlite")
    write(srv.path / "activity.json", activity)
    measures["activity"] = {
        k: v for k, v in activity.items() if k not in ("copies", "api_intervals")
    }
    timeline = srv.path / "timeline.json"
    write(
        timeline,
        dict(
            **measures,
            trace_sha256=graph.p.wrapper.digest(srv.path / "device.nsys-rep"),
        ),
    )
    summary = {k: v for k, v in measures.items() if k not in ("jobs", "kernels")}
    print(
        label,
        {k: v for k, v in summary.items() if k not in ("units", "activity")},
        flush=True,
    )
    return dict(**summary, timeline=str(timeline), sample=sample)


def summarize(groups, mode):
    samples = [g[mode] for g in groups]
    targets = [r for s in samples for r in s["targets"]]
    result = dict(
        median_ms=median(s["total_ns"] for s in samples) / 1e6,
        max_child_kib=max(s["largest_child_kib"] for s in samples),
        median_latency_ms=median(r["total_ns"] for r in targets) / 1e6,
        worst_latency_ms=max(r["total_ns"] for r in targets) / 1e6,
        median_targets_per_s=median(s["targets_per_s"] for s in samples),
        paired_vs={
            other: median(g[other]["total_ns"] / g[mode]["total_ns"] for g in groups)
            for other in groups[0]
        },
    )
    if mode != "stock":
        result.update(
            queue_us={
                n: median(r["physical"][n]["queue_us"] for r in targets)
                for n in graph.UNITS
                if "queue_us" in targets[0]["physical"][n]
            },
            max_arena_used=max(s["peak_arena_used"] for s in samples),
            max_lexer_bytes=max(s["peak_lexer_arena"] for s in samples),
            max_retained_bytes=max(s["retained_bytes"] for s in samples),
        )
    if mode == "grouped":
        participants = [r for s in samples for r in s["batches"]]
        result.update(
            grouped_members=sum(r["size"] > 1 for r in participants),
            total_members=len(participants),
            physical_groups=sum(r["leader"] == r["nonce"] for r in participants),
            batch_wait_us=median(r["wait_us"] for r in participants),
        )
    return result


def run_width(root, report, ids, width, modes, smoke):
    prefix = f"n{width}"
    rng = random.Random(163 + width)
    result = dict(cold={}, steady=[], workers={})
    native = []
    for mode in rng.sample(modes, len(modes)):
        tag = f"{prefix}-cold-{mode}"
        with worker(root, report, tag, mode) as srv:
            sample = batch(root, report, ids, width, mode, tag, srv)
        if srv:
            sample["service"] = srv.stats
            native.extend(sample["targets"])
        start = srv.start if srv else sample["preparation_start_ns"]
        sample["cold_start_ns"] = start
        sample["cold_through_cargo_ns"] = sample["last_cargo_exit_ns"] - start
        sample["cold_before_gate_ns"] = sample["start_ns"] - start
        require(
            start
            <= sample["preparation_start_ns"]
            < sample["start_ns"]
            < sample["last_cargo_exit_ns"]
            <= sample["end_ns"],
            tag,
        )
        # Startup and shutdown of a dedicated service are isolated from
        # input preparation and output verification. Show the additive cost.
        sample["charged_ns"] = sample["total_ns"] + (
            srv.stats["startup_ns"] + srv.stats["shutdown_ns"] if srv else 0
        )
        if srv and "compiler" in srv.stats:
            compiler = srv.stats["compiler"]
            sample["charged_ns"] += compiler["startup_ns"] + compiler["shutdown_ns"]
        result["cold"][mode] = sample
    graph.parity(native)
    if smoke:
        return result
    with ExitStack() as stack:
        services = {
            m: stack.enter_context(worker(root, report, f"{prefix}-steady-{m}", m))
            for m in modes
        }
        for i in range(4):
            group = {}
            for mode in rng.sample(modes, len(modes)):
                sample = batch(
                    root,
                    report,
                    ids,
                    width,
                    mode,
                    f"{prefix}-round{i}-{mode}",
                    services[mode],
                )
                if mode != "stock":
                    graph.parity([native[0], *sample["targets"]])
                group[mode] = sample
            result["steady"].append(group)
    result["workers"] = {m: s.stats for m, s in services.items() if s}
    result["median_ms"] = {
        m: median(g[m]["total_ns"] for g in result["steady"][1:]) / 1e6 for m in modes
    }
    print(prefix, result["median_ms"], flush=True)
    result["summary"] = {m: summarize(result["steady"][1:], m) for m in modes}
    write(root / f"{prefix}-measurements.json", result)
    result["traces"] = {
        m: profile(root, report, ids, width, m, native[0])
        for m in modes
        if m in ("serial", "live", "grouped", "streams", "indexed", "native")
    }
    result["controls"] = controls(root, report, ids, width, modes)
    return result


def main(development, smoke, width, no_grouped, controls_only, streams):
    affinity = sorted(os.sched_getaffinity(0))[:8]
    require(len(affinity) == 8, "needs eight CPUs")
    os.sched_setaffinity(0, affinity)
    root, report = graph.prepare(development)
    ids = count(1)
    modes = MODES[:-1] if no_grouped else MODES
    if streams:
        programs = graph.c.ROOT / "runs/graph-streams"
        report["stream_workers"] = {
            dev: dict(sha256=graph.p.wrapper.digest(programs / dev))
            for dev in graph.p.DEVICES
        }
        graph.p.check_workers(programs, report["stream_workers"])
        require(
            report["stream_workers"]["gpu"]
            != load(root / "identity.json")["workers"]["gpu"],
            "identical GPU binaries",
        )
        modes += ("streams",)
    report.update(
        affinity=affinity,
        modes=modes,
        smoke=smoke,
        controls_only=controls_only,
        widths={},
    )
    for n in [width] if width else ([4] if smoke else WIDTHS):
        if controls_only:
            data = dict(controls=controls(root, report, ids, n, modes))
        else:
            data = run_width(root, report, ids, n, modes, smoke)
        report["widths"][n] = data
        write(root / f"n{n}.json", data)
    if 8 in report["widths"] and not smoke and not controls_only:
        eight = report["widths"][8]
        times = eight["median_ms"]
        report["overlap_proven"] = (
            eight["traces"]["live"]["cross_target_overlap_ns"] > 0
        )
        report["beats_three_controls"] = all(
            times["live"] < times[k] for k in ("stock", "cpu", "serial")
        )
        if streams:
            lexer = eight["traces"]["streams"]["units"][LEX]
            report["lexer_overlap_ns"] = lexer["cross_target_overlap_ns"]
            report["streams_beat_live_and_cpu"] = times["streams"] < min(
                times["live"], times["cpu"]
            )
    write(root / "results.json", report)
    print(root / "results.json", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--development", action="store_true")
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--smoke", action="store_true")
    group.add_argument("--controls-only", action="store_true")
    cli.add_argument("--width", type=int, choices=WIDTHS)
    cli.add_argument("--no-grouped", action="store_true")
    cli.add_argument("--streams", action="store_true")
    main(**vars(cli.parse_args()))
