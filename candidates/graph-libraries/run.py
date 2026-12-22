"""Fresh release dependency pair on the native source compiler and stock consumers."""

import argparse
from projection import project
from collections import Counter
import json
from pathlib import Path
import random
import shutil
from statistics import median
import subprocess
import sys
import tempfile
from time import monotonic_ns as clock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "source-programs"))
from check_programs import FLAT, LIB, constant  # noqa: E402
from source_graph import (  # noqa: E402
    CLIENT,
    Service,
    SOURCE,
    check,
    check_unicode,
    control,
    corpus,
    graph,
    receipts,
    require,
    resident,
    sha,
    library,
)

PAIR = {LIB, SOURCE}
COMMAND = corpus.build_command(graph.PACKAGE, "release")
WORKERS = {"cpu": FLAT, "gpu": check.WORKER}


def save(path, data):
    path.write_text(json.dumps(data, indent=2, default=str) + "\n")


def environment(srv):
    # Set tracked choices at the Cargo boundary so no-op checks see the same inputs.
    return dict(
        srv.env,
        RUSTC_GPU_BACKEND=str(CLIENT),
        RUSTC_GPU_SOURCE_ABI=control.PIN[:9],
        RUSTC_GPU_SOURCE_RLIB="unicode_xid,bench_input",
        RUSTC_GPU_SOURCE_CONSTANT=LIB,
        RUSTC_GPU_SOURCE_BUNDLE=str(check_unicode.TEMPLATE),
        RUSTC_GPU_REQUIRE_SOURCE_RLIB="1",
        GPU_SSA_MASK="31",
    )


def prepare():
    corpus.cases()
    check.unicode_source("unicode-xid", "0.2.6")
    check.unicode_source("rustc_lexer", "0.1.0")
    info = control.preflight()
    info["candidate"] = control.verified_candidate(check.RUSTC, info["fork"])
    info["workers"] = resident.identity()
    require(
        control.output(FLAT, "--version") == info["workers"]["native"],
        "stale CPU worker",
    )
    info["workers"]["cpu"] = sha(FLAT.read_bytes())
    root = Path(tempfile.mkdtemp(prefix="graph-libraries-", dir=check.WORKER.parent))
    print(root, flush=True)
    subprocess.run(
        [
            "rustc",
            "--edition=2021",
            "-O",
            HERE / "dispatch.rs",
            "-o",
            root / "dispatch",
        ],
        check=True,
    )
    info["dispatch"] = sha((root / "dispatch").read_bytes())
    save(root / "identity.json", info)
    work, _ = graph.workspace(root / "frozen")
    return root, work


def record(name, folder):
    cwd, driver, *args = (folder / (name + ".command")).read_text().split("\0")
    require(driver == str(check.RUSTC if name in PAIR else control.RUSTC), driver)
    require(args[args.index("--crate-name") + 1] == name, name)
    return dict(cwd=cwd, command=[driver, *args])


def verify_pair(srv, base, row, folder, units, binary, bias, probe):
    wanted = set(row["rebuilt"]) & PAIR
    events = srv.completed(base + len(wanted))[base:]
    stderr = (folder / "cargo.err").read_text()
    linked = Counter(graph.text_symbols(binary))
    details = row["dependency"] = {}
    for name in sorted(wanted):
        unit = units[name]
        if name == SOURCE:
            rec = receipts(stderr, [SOURCE])[SOURCE]
            info = library(unit, rec, linked, binary, folder if probe else None)
            (meta,) = [
                resident.fields(s[4:])
                for s in stderr.splitlines()
                if s.startswith("GPU library scope=" + info["scope"] + " ")
            ]
            require(meta["exports"] == "2", meta)
            key, size = "object", "elf"
        else:
            rec, meta, data, interface = constant(
                "\n".join(
                    s
                    for s in stderr.splitlines()
                    if not s.startswith("GPU library ") or "exports=1 " in s
                ),
                Path(unit["target"]["src_path"]),
                4,
                bias,
            )
            info = dict(upload=len(data), metadata=len(interface), receipt=rec)
            key, size = "interface", "metadata"
        require(
            meta["source_bodies"] == meta["source_mir_keys"] == "0"
            and meta["linked"] == "1",
            meta,
        )
        (event,) = [r for r in events if r["request"] == rec["request"]]
        require(
            event[key] == rec[key]
            and event["flags"] == 248
            and event["upload"] == info["upload"]
            and event[size] == info[size]
            and bytes.fromhex(event["magic"])[::-1]
            == (b"SRC4" if name == SOURCE else b"SRC5")
            and row["start_ns"] // 1000
            <= event["sent"]
            <= event["received"]
            <= event["begin"]
            <= event["complete"]
            <= row["end_ns"] // 1000
            and stderr.splitlines().count(
                f"GPU resident nonce={event['nonce']} bytes={event[size] + 16}"
            )
            == 1,
            event,
        )
        details[name] = dict(info, physical=event, cost=meta)


def build(
    root,
    tag,
    work,
    target,
    srv=None,
    *,
    dirty=graph.UNITS,
    bias=1,
    probe=False,
    dispatch=None,
):
    folder = root / tag
    folder.mkdir()
    env = graph.env(target, "stock")
    if srv:
        srv.check_identity()
        base = len(srv.rows())
        env.update(
            environment(srv),
            RUSTC_WRAPPER=str(dispatch or root / "dispatch"),
            GRAPH_FORK=str(check.RUSTC),
            GRAPH_SYSROOT=str(control.SYSROOT),
            GRAPH_LOG=str(folder),
        )
    start = clock()
    p = subprocess.run(COMMAND, cwd=work, env=env, capture_output=True, timeout=90)
    end = clock()
    (folder / "cargo.err").write_bytes(p.stderr)
    (folder / "cargo.out").write_bytes(p.stdout)
    require(not p.returncode, (tag, p.stdout[-900:], p.stderr[-1800:]))
    events = [
        e
        for e in map(json.loads, p.stdout.splitlines())
        if e["reason"] == "compiler-artifact"
    ]
    units = {e["target"]["name"]: e for e in events}
    actual = {k for k, e in units.items() if not e["fresh"]}
    require(
        len(events) == len(units) and units.keys() == graph.UNITS and actual == dirty,
        (tag, actual, dirty),
    )
    binary = target / "release/compiler"
    require(str(binary) == units["compiler"]["executable"], tag)
    graph.outputs(binary, bias - 1)
    row = dict(
        tag=tag,
        start_ns=start,
        end_ns=end,
        elapsed_ns=end - start,
        rebuilt=sorted(actual),
        binary=sha(binary.read_bytes()),
    )
    if srv:
        require({f.stem for f in folder.glob("*.command")} == actual, tag)
        row["dispatch"] = {k: record(k, folder) for k in sorted(actual)}
        verify_pair(srv, base, row, folder, units, binary, bias, probe)
    else:
        require(b"GPU resident " not in p.stderr, tag)
    save(folder / "result.json", row)
    print(tag, round((end - start) / 1e6, 2), "ms", row["rebuilt"], flush=True)
    return row


def archive(target, name):
    (path,) = (target / "release/deps").glob("lib" + name + "-*.rlib")
    return path


def verify_client(folder, libraries, bias, changed=False, *, metadata=False):
    """Pristine rustc imports both emitted libraries. The array length requires CTFE."""
    exe = folder / ("client.rmeta" if metadata else "client")
    args = [control.RUSTC, "--edition=2021", HERE / "client.rs", "-O", "-o", exe]
    for name in sorted(PAIR):
        args.extend(["--extern", f"{name}={libraries[name]}"])
    if metadata:
        args.append("--emit=metadata")
    subprocess.run(args, capture_output=False, check=True, timeout=60)
    if metadata:
        require(exe.exists(), exe)
        return
    observed = control.output(exe)
    values = [3, 0, 3, 0, 3 if changed else 2, 3, 0]
    require(observed == f"{bias} {values}", observed)
    return observed


def inspect_build(root, row, target, bias=1, changed=False):
    """Follow actual archive imports, including the stock inlining distinction."""
    folder = root / row["tag"]
    deps = {k: archive(target, k) for k in sorted(PAIR)}
    row["client"] = verify_client(folder, deps, bias, changed)
    lexer = archive(target, "rustc_lexer")
    nm = subprocess.run(["nm", "-u", lexer], capture_output=True, check=True, text=True)
    (folder / "lexer.nm").write_text(nm.stdout)
    imports = Counter(
        line.split()[-1] for line in nm.stdout.splitlines() if "xid" in line.lower()
    )
    row["xid_refs"] = dict(imports)
    symbols = graph.text_symbols(deps[SOURCE])
    method_names = (
        ("is_xid_start", "is_xid_continue")
        if "dependency" in row
        else ("XID_Start", "XID_Continue")
    )
    require(
        len(imports) == 2
        and all(sym in symbols for sym in imports)
        and all(any(fn in sym for sym in imports) for fn in method_names),
        imports,
    )
    row["archives"] = {
        name: dict(
            rlib=sha(p.read_bytes()), rmeta=sha(p.with_suffix(".rmeta").read_bytes())
        )
        for name, p in deps.items()
    }
    if "unicode_xid" in row.get("dependency", {}) and "rustc_lexer" in row["dispatch"]:
        row["projection"] = project(
            folder, row, control, check.RUSTC, graph.env(target, "stock")
        )
    row["traits"] = {k: sum(k in s for s in symbols) for k in method_names}
    return row


def metadata_and_fault(root, row, srv):
    """Replay the actual Cargo invocations with only metadata requested."""
    meta = root / (row["tag"] + "-meta")
    meta.mkdir()
    emitted = {}
    env = dict(graph.env(meta / "target", "stock"), **environment(srv))
    report = {}
    for name in sorted(PAIR):
        entry = row["dispatch"][name]
        args = entry["command"].copy()
        args[args.index("--emit=dep-info,metadata,link")] = "--emit=dep-info,metadata"
        args[args.index("--out-dir") + 1] = str(meta)
        start = len(srv.rows())
        p = subprocess.run(
            args, cwd=entry["cwd"], env=env, capture_output=True, timeout=60
        )
        (meta / f"{name}.err").write_bytes(p.stderr)
        require(
            not p.returncode
            and b"source_bodies=0 source_mir_keys=0 linked=0" in p.stderr,
            p.stderr[-800:],
        )
        (obs,) = srv.completed(start + 1)[start:]
        prior = row["dependency"][name]["physical"]
        key = "interface" if name == LIB else "object"
        require(
            all(obs[k] == prior[k] for k in ("request", key, "magic", "upload")), obs
        )
        (emitted[name],) = meta.glob(f"lib{name}-*.rmeta")
        report[name] = dict(event=obs, metadata=sha(emitted[name].read_bytes()))
    require(not list(meta.glob("*.rlib")) and not list(meta.glob("*.o")), meta)
    verify_client(meta, emitted, 1, metadata=True)
    # Valid stock Rust, unsupported by this source grammar. The selected
    # compiler must return a real rejection without producing a library.
    bad = root / (row["tag"] + "-reject")
    bad.mkdir()
    source = bad / "bad.rs"
    source.write_text("pub const BIAS: u32 = 1 + 1;\n")
    entry = row["dispatch"][LIB]
    args = entry["command"].copy()
    (i,) = [i for i, arg in enumerate(args) if arg.endswith(".rs")]
    args[i] = str(source)
    args[args.index("--out-dir") + 1] = str(bad)
    before = len(srv.rows())
    p = subprocess.run(args, cwd=entry["cwd"], env=env, capture_output=True, timeout=60)
    (bad / "stderr").write_bytes(p.stderr)
    require(
        p.returncode
        and b"device rejected" in p.stderr
        and not any(f.suffix in (".rlib", ".rmeta", ".o", ".d") for f in bad.iterdir()),
        p.stderr[-900:],
    )
    (event,) = srv.completed(before + 1)[before:]
    require(
        bytes.fromhex(event["magic"])[::-1] == b"SRC5" and event["metadata"] == 16,
        event,
    )
    report["rejected"] = event
    return report


def path_edits(root, mode, srv):
    """One local graph per mode. Never edit Cargo's registry cache."""
    d = root / ("edit-" + mode)
    work, target = graph.workspace(d)
    source = check.unicode_source("unicode-xid", "0.2.6")
    local = shutil.copytree(source.parents[1], d / "unicode-xid")
    with (work / "Cargo.toml").open("a") as f:
        f.write('\n[patch.crates-io]\nunicode-xid = { path = "../unicode-xid" }\n')
    subprocess.run(
        ["cargo", "update", "--offline", "-p", "unicode-xid"],
        cwd=work,
        env=graph.env(target, "stock"),
        check=True,
        timeout=30,
    )

    def step(tag, dirty, bias=1, changed=False):
        trial = build(
            d,
            tag,
            work,
            target,
            srv,
            dirty=dirty,
            bias=bias,
            dispatch=root / "dispatch",
        )
        binary = target / "release/compiler"
        arg = "\u0301"
        trial["marker"] = control.output(binary, arg)
        require(trial["marker"] == str(bias + (2 if changed else 0)), trial["marker"])
        return inspect_build(d, trial, target, bias, changed)

    trials = {"base": step("base", graph.UNITS)}
    old = work / "bench-input/src/lib.rs"
    old.write_text("pub const BIAS: u32 = 9;\n")
    trials["constant"] = step("constant", {LIB, "compiler"}, 9)
    table = local / "src/tables.rs"
    text = table.read_text()
    require(text.count("XID_Start_table)") == 1, table)
    table.write_text(text.replace("XID_Start_table)", "XID_Continue_table)"))
    trials["predicate"] = step(
        "predicate", {SOURCE, "rustc_lexer", "compiler"}, 9, True
    )
    trials["noop"] = step("noop", set(), 9, True)
    require(
        trials["noop"]["binary"] == trials["predicate"]["binary"]
        and len({r["binary"] for r in trials.values()}) == 3,
        "unchanged edit",
    )
    save(d / "results.json", trials)
    return trials


def screen(root, work):
    """Cold and next clean build share only a service, never targets."""
    from contextlib import nullcontext

    groups = []
    rng = random.Random(161)
    for i in range(4):
        rows = {}
        for mode in rng.sample(["stock", *WORKERS], 3):
            service = (
                Service(
                    root / f"worker-{i}-{mode}",
                    slots=2,
                    executable=WORKERS[mode],
                    warm=True,
                )
                if mode in WORKERS
                else nullcontext()
            )
            with service as srv:
                for phase in ("cold", "persistent"):
                    tag = f"{phase}-{i}-{mode}"
                    row = build(root, tag, work, root / "targets" / tag, srv)
                    row["total_ns"] = row["end_ns"] - (
                        srv.start if phase == "cold" and srv else row["start_ns"]
                    )
                    rows[phase + "-" + mode] = row
            if srv:
                rows["cold-" + mode]["service"] = srv.stats
        for phase in ("cold", "persistent"):
            cpu, gpu = (rows[f"{phase}-{mode}"] for mode in WORKERS)
            require(cpu["binary"] == gpu["binary"], "worker divergence")
            for name, key in [(SOURCE, "object"), (LIB, "interface")]:
                require(
                    cpu["dependency"][name]["physical"][key]
                    == gpu["dependency"][name]["physical"][key],
                    name,
                )
        groups.append(rows)
        save(root / "screen.json", groups)
    result = {}
    for phase in ("cold", "persistent"):
        for mode in ("stock", *WORKERS):
            key = phase + "-" + mode
            rows = groups[1:]
            result[key] = dict(
                total_ms=median(g[key]["total_ns"] for g in rows) / 1e6,
                relative_to_gpu=median(
                    g[key]["total_ns"] / g[phase + "-gpu"]["total_ns"] for g in rows
                ),
            )
    print("screen", result, flush=True)
    return result


def profile(root, work):
    from check_programs import tracing

    with Service(root / "timeline", slots=2, trace=True, warm=True) as srv:
        row = build(root, "trace", work, root / "targets/trace", srv)
    timeline = tracing.inspect(srv, row["elapsed_ns"])
    for item in row["dependency"].values():
        nonce = item["physical"]["nonce"]
        item["kernel_us"] = (
            sum(end - start for n, start, end, *_ in timeline["kernels"] if n == nonce)
            / 1e3
        )
    save(root / "timeline.json", timeline)
    return dict(
        sample=row,
        overlap_us=timeline["overlap_us"],
        union_ns=timeline["kernel_union_ns"],
    )


def main(smoke):
    root, work = prepare()
    report = dict(command=COMMAND, smoke=smoke)
    target = root / "targets/stock"
    report["stock"] = build(root, "stock", work, target)
    if not smoke:
        inspect_build(root, report["stock"], target)
        report["edits"] = {"stock": path_edits(root, "stock", None)}
    for mode, worker in WORKERS.items():
        target = root / "targets" / mode
        with Service(
            root / ("service-" + mode), slots=2, executable=worker, warm=True
        ) as srv:
            sample = report[mode] = build(root, mode, work, target, srv, probe=True)
            if not smoke:
                inspect_build(root, sample, target)
                sample["metadata_check"] = metadata_and_fault(root, sample, srv)
                edits = report["edits"][mode] = path_edits(root, mode, srv)
                for tag, r in edits.items():
                    ref = report["edits"]["stock"][tag]
                    require(
                        all(r[k] == ref[k] for k in ("marker", "client", "rebuilt")),
                        tag,
                    )
        report[mode]["service"] = srv.stats
        save(root / "progress.json", report)
    require(report["cpu"]["binary"] == report["gpu"]["binary"], "worker divergence")
    if not smoke:
        report["screen"] = screen(root, work)
        report["trace"] = profile(root, work)
    save(root / "results.json", report)
    print(root / "results.json", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true")
    main(**vars(parser.parse_args()))
