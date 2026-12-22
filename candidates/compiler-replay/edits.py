"""Paired Cargo edits in persistent, isolated targets. All probes run outside build timing."""

from pathlib import Path
import os
import random
import re
from statistics import median

LIBRARY = ("if input.is_empty() {", "if input.len() <= 1 {")
VISIBILITY = ("pub fn tokenize(", "pub(crate) fn tokenize(")
BOTH = {"compiler", "rustc_lexer"}


def archive(target):
    (path,) = (target / "release/deps").glob("librustc_lexer-*.rlib")
    return path


def runtime(cargo, binary, bias, row):
    previous = os.sched_getaffinity(0)
    try:
        os.sched_setaffinity(0, {6})
        row.update(cargo.stock_graph.quality(binary, bias=bias))
    finally:
        os.sched_setaffinity(0, previous)


def worker_rows(server):
    return [
        s
        for s in server.log.read_text().splitlines()
        if s.startswith(("library ", "request "))
    ]


def verify_workers(p, state, folder, row, before):
    """Match both selected services to physical rows, including zero-work attempts."""
    _, _, servers, stats = state
    mode = row["mode"]
    native = "-" in mode
    device = mode.split("-")[-1]
    expected = []
    if "receipt" in row:
        expected.append("library")
    consumer = native and not row["exit"] and "compiler" in row["dispatch"]
    if consumer:
        expected.append("request")
    for d, server in servers.items():
        new = worker_rows(server)[before[d] :]
        p.require(
            [line.split()[0] for line in new] == (expected if d == device else []),
            (folder, d, new, expected),
        )
        if new and new[0].startswith("library "):
            hit = row["library"] = p.resident.fields(new[0])
            r = row["receipt"]
            p.require(
                hit["tag"] == folder.name
                and int(hit["nonce"]) == r["library_nonce"]
                and int(hit["typed"]) == int(mode.startswith("typed"))
                and hit["status"] == "0"
                and r["accepted_ns"] // 1000
                <= int(hit["begin"])
                <= int(hit["complete"])
                <= r["finished_ns"] // 1000,
                hit,
            )
    row["worker_requests"] = expected
    p.require((folder / "program.json").exists() == consumer, folder)
    if not consumer:
        return
    details = row["program"] = p.read(folder / "program.json")
    log = (folder / "program.err").read_text()
    receipts = [
        p.resident.fields(line[4:])
        for line in log.splitlines()
        if line.startswith("GPU receipt ")
    ]
    physical = row["physical"] = servers[device].rows()[-1]
    p.resident.verify([physical], log, receipts, expected_flags=31 << 3)
    p.require(
        details["pid"] == stats["program_pids"][device] == int(receipts[0]["pid"])
        and receipts[0]["crate"] == "compiler"
        and details["backend"] == "native"
        and details["archive"] == row["archive"]
        and row["dispatch"]["compiler"] == details["begin_ns"]
        and details["start_ns"] // 1000
        <= physical["sent"]
        <= physical["complete"]
        <= details["end_ns"] // 1000,
        folder,
    )


def edited(root, report, program, state):
    p = program
    cargo = p.cargo
    modes = p.journey.MODES
    driver, shared, servers, _ = state
    project = root / "path/workspace"
    lib, leaf = cargo.stock_graph.journey.prepare(root / "path")
    config = dict(report["config"], project=project, lib=lib)
    original_lib, original_leaf = lib.read_bytes(), leaf.read_bytes()
    groups = report["edits"] = []
    rng = random.Random(126)
    digest = p.wrapper.digest

    def build(mode, step, changed, *, fresh=False, bias=0, error=None):
        tag = f"edit-{trial}-{step}-{mode}" + ("-fresh" if fresh else "")
        folder = root / "attempts" / tag
        target = root / "targets" / tag if fresh else targets[mode]
        initial = fresh or step == "prime"
        p.require(target.exists() != initial, target)
        cfg = dict(config, bias=bias)
        if "-" in mode:
            device = mode.split("-")[1]
            server = servers[device]
            server.check_identity()
            if device == "cpu":
                maps = Path(f"/proc/{server.pid}/maps").read_text()
                p.require(not re.search("cuda|nvidia", maps, re.I), "GPU in CPU worker")
            cfg.update(
                driver=driver,
                program="native",
                program_env=p.program_env(p.resident.CLIENT, server),
            )
            if "rustc_lexer" not in changed:
                cfg["prior_archive"] = (
                    library[mode]["archive"] if step == "stale" else prior[mode]
                )
        before = {d: len(worker_rows(s)) for d, s in servers.items()}
        row = p.journey.build(
            root,
            cargo,
            cfg,
            mode,
            tag,
            target=target,
            shared=shared,
            changed=changed,
            edited=step == "library",
            error=error,
        )
        path = archive(target)
        row.update(
            archive=digest(path),
            metadata=digest(path.with_suffix(".rmeta")),
            target=str(target),
            sources=dict(library=digest(lib), consumer=digest(leaf)),
            total_ns=row["elapsed_ns"],
            bias=bias,
        )
        if "receipt" in row:
            p.require(
                all(row[key] == row["receipt"][key] for key in ("archive", "metadata")),
                tag,
            )
            if not row["exit"]:
                prior[mode] = row["archive"]
        if "compiler" in row["dispatch"]:
            args = p.read(folder / "compiler.dispatch")["command"]
            p.require(
                [s for s in args if s.startswith("rustc_lexer=")]
                == [f"rustc_lexer={path}"],
                tag,
            )
        verify_workers(p, state, folder, row, before)
        if error:
            row["expected_error"] = error
            if error == "E0603":
                data = (folder / "cargo.err").read_bytes() + (
                    folder / "cargo.out"
                ).read_bytes()
                p.require(b"tokenize" in data and b"private" in data, tag)
        elif step in ("consumer", "library") and not fresh:
            exe = target / "release/compiler"
            runtime(cargo, exe, bias, row)
            if trial == 0 and mode.endswith("-gpu"):
                symbols = p.control.output("nm", "--defined-only", exe).splitlines()
                (main,) = [
                    s.split()[-1] for s in symbols if s.endswith("8compiler4main")
                ]
                row["traps"] = [
                    cargo.require_trap(exe, folder / ("trap-" + s), s, args=["abc"])
                    for s in (main, "gpu_rust_65", "gpu_advance_token")
                ]
        p.write(folder / "sample.json", row)
        return row

    def group(step, changed, *, bias=0, error=None, reference=False):
        rows = current[step] = {}
        if reference:
            units = cargo.UNITS - ({"compiler"} if error else set())
            ref = current["references"][step] = build(
                "stock", step, units, fresh=True, bias=bias, error=error
            )
        for mode in rng.sample(modes, len(modes)):
            rows[mode] = build(mode, step, changed, bias=bias, error=error)
        for mode, row in rows.items():
            baseline = ref if reference else rows["stock"]
            p.require(
                row["sources"] == baseline["sources"]
                and row["exit"] == baseline["exit"]
                and row.get("output") == baseline.get("output"),
                (mode, step),
            )
            if "receipt" in row or "physical" in row:
                cpu = rows[mode.split("-")[0] + "-cpu"]
                if "receipt" in row:
                    for key in ("object", "packet", "archive", "metadata"):
                        p.require(
                            row["receipt"][key] == cpu["receipt"][key],
                            (step, mode, key),
                        )
                if "physical" in row:
                    for key in ("object", "request"):
                        p.require(
                            row["physical"][key] == cpu["physical"][key],
                            (step, mode, key),
                        )
        p.write(root / "progress.json", report)
        return rows

    for trial in range(3):
        targets = {mode: root / "targets" / f"edits-{trial}-{mode}" for mode in modes}
        prior = {}
        current = {"references": {}}
        groups.append(current)
        prime = group("prime", cargo.UNITS)
        bias = cargo.corpus.edit(project, "compiler", "leaf")
        consumer = group("consumer", {"compiler"}, bias=bias, reference=True)
        leaf.write_bytes(original_leaf)
        restore = group("restore", {"compiler"})
        cargo.delivery.tokens.replace(lib, *LIBRARY)
        library = group("library", BOTH, reference=True)
        if trial == 2:
            stale_data = {
                m: archive(targets[m]).read_bytes() for m in modes if "-" in m
            }
        lib.write_bytes(original_lib)
        revert = group("revert", BOTH)
        cargo.delivery.tokens.replace(lib, *VISIBILITY)
        breaking = group("breaking", {"rustc_lexer"}, error="E0603", reference=True)
        lib.write_bytes(original_lib)
        repair = group("repair", BOTH, reference=True)
        noop = group("noop", set())
        for m in modes:
            seed = prime[m]
            p.require(
                consumer[m]["output"] != seed["output"] != library[m]["output"]
                and consumer[m]["binary"] != seed["binary"]
                and consumer[m]["archive"] == seed["archive"] == restore[m]["archive"]
                and library[m]["archive"] != revert[m]["archive"]
                and breaking[m]["metadata"] != revert[m]["metadata"]
                and restore[m]["output"]
                == revert[m]["output"]
                == repair[m]["output"]
                == seed["output"]
                and noop[m]["binary"] == repair[m]["binary"]
                and noop[m]["archive"] == repair[m]["archive"],
                (trial, m),
            )
            if "-" in m:
                p.require(
                    seed["text"] != library[m]["text"]
                    and seed["text"]
                    == revert[m]["text"]
                    == breaking[m]["text"]
                    == repair[m]["text"]
                    and seed["physical"]["object"] != consumer[m]["physical"]["object"],
                    (trial, m),
                )

    # Outside all paired measurements, substitute a genuinely older dependency
    # and its matching digest. Only the server's own record can detect this.
    stale = report["stale"] = {}
    bias = cargo.corpus.edit(project, "compiler", "leaf")
    for mode, data in stale_data.items():
        target = targets[mode]
        path = archive(target)
        stat = path.stat()
        valid = path.read_bytes()
        p.require(data != valid, mode)

        def put(blob):
            path.write_bytes(blob)
            os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))

        try:
            put(data)
            bad = build(mode, "stale", set(), bias=bias, error="stale dependency")
            p.require(bad["archive"] == library[mode]["archive"], mode)
        finally:
            put(valid)
        fixed = build(mode, "recover", {"compiler"}, bias=bias)
        p.require(
            fixed["archive"] == repair[mode]["archive"]
            and fixed["output"] == current["references"]["consumer"]["output"],
            mode,
        )
        stale[mode] = dict(rejected=bad, recovery=fixed)
    leaf.write_bytes(original_leaf)
    p.require(
        leaf.read_bytes() == original_leaf and lib.read_bytes() == original_lib, project
    )

    report["edit_medians"] = {}
    for step in ("consumer", "library", "noop"):
        summary = report["edit_medians"][step] = {}
        for mode in modes:
            rows = [g[step][mode] for g in groups]
            entry = summary[mode] = dict(
                total_ms=median(r["elapsed_ns"] for r in rows) / 1e6,
                speedup=median(
                    g[step]["stock"]["elapsed_ns"] / g[step][mode]["elapsed_ns"]
                    for g in groups
                ),
            )
            if mode.endswith("-gpu"):
                cpu = mode.replace("-gpu", "-cpu")
                entry["cpu_ratio"] = median(
                    g[step][cpu]["elapsed_ns"] / g[step][mode]["elapsed_ns"]
                    for g in groups
                )
            if step != "noop":
                entry["runtime_ratio"] = median(
                    g[step][mode]["runtime_median_ns"]
                    / g[step]["stock"]["runtime_median_ns"]
                    for g in groups
                )
        print(step, summary, flush=True)
    p.write(root / "progress.json", report)
