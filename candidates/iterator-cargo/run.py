"""Measure delivery of the native iterator to the untouched compiler package."""
import contextlib
import importlib.util
import json
import os
from pathlib import Path
import random
import shutil
from statistics import median
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
DELIVERY = HERE.parent / "lexer-delivery"
ITERATOR = HERE.parent / "lexer-iterator"
spec = importlib.util.spec_from_file_location("delivery", DELIVERY / "run.py")
delivery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(delivery)
from inputs import STOCK, FORK, control, invoke, require, sha, unicode_source, write
from probe import require_trap
import corpus

spec = importlib.util.spec_from_file_location("stock_graph", HERE.parent / "stock-graph/run.py")
stock_graph = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stock_graph)

PACKAGE = "compiler"
BUILD = corpus.build_command(PACKAGE, "release")
BODIES = sorted([*delivery.tokens.BODIES, 63, 65])
UNITS = {PACKAGE, "rustc_lexer", "unicode_xid", "bench_input"}


def setup(root):
    corpus.cases()
    lib = unicode_source("rustc_lexer", "0.1.0")
    unicode_source("unicode-xid", "0.2.6")
    shutil.copytree(corpus.SUITE, root / "project")
    pin = delivery.pin(root, build=BUILD, lib=lib)
    return dict(stock=STOCK, fork=FORK, sysroot=control.SYSROOT, pin=control.PIN[:9],
                lib=lib, iterator=True, xid=pin.pop("xid"), dep=pin)


def check_dispatch(path):
    argv = json.loads(path.read_text())["command"]
    require(argv[0] == str(STOCK), argv)
    flags = [argv[i+1] if v == "-C" else v[2:] for i, v in enumerate(argv) if v.startswith("-C")]
    for key, expected in (("panic", "unwind"), ("codegen-units", "16"), ("opt-level", "3")):
        values = [f.split("=", 1)[1] for f in flags if f.startswith(key + "=")]
        require(values == [expected] or (key == "panic" and not values), (path, key, values))


def escape(folder, deps):
    archive, = deps.glob("librustc_lexer-*.rlib")
    meta, = deps.glob("librustc_lexer-*.rmeta")
    for unit in (archive, meta):
        _, message = invoke(folder, "escape-" + unit.suffix[1:],
                            [STOCK, "--edition=2021", "--emit=metadata", ITERATOR / "escape.rs",
                             "--extern", f"rustc_lexer={unit}", "-L", f"dependency={deps}",
                             "-o", folder / "unexpected.rmeta"], code=1)
        require("E0597" in message and not (folder / "unexpected.rmeta").exists(), message)


def check_binary(folder, exe, row, delta, edited, probe, measure):
    args, expected_value = corpus.cases()[PACKAGE]
    tests = [(args[0], expected_value), ("αβ á", 8), ("a", 1 if edited else 2)]
    row["output"] = {}
    for value, expected in tests:
        corpus.check_output(exe, [value], expected + delta)
        row["output"][value] = expected + delta
    row["binary"] = sha(exe.read_bytes())
    if measure:
        previous = os.sched_getaffinity(0)
        try:
            os.sched_setaffinity(0, {6})
            row.update(stock_graph.quality(exe))
        finally:
            os.sched_setaffinity(0, previous)
    if probe:
        escape(folder, exe.parent / "deps")
        if "receipt" in row:
            entries = [row["receipt"][k] for k in ("entry", "callback")]
            row["traps"] = [require_trap(exe, folder / ("trap-" + s), s, args=args)
                            for s in (*entries, "gpu_first_token", "gpu_advance_token")]


def build(root, config, mode, tag, *, target=None, shared=None, fault=None, stale=None,
          error=None, changed=UNITS, probe=False, measure=False, delta=0, edited=False,
          timings=False):
    d = root / "attempts" / tag
    d.mkdir(parents=True)
    target = target or root / "targets" / tag
    env = delivery.build_env(target)
    require(env["RUSTFLAGS"] == "" and BUILD[BUILD.index("--jobs") + 1] == "8", BUILD)
    native = mode in ("cpu", "gpu")
    if mode == "disabled":
        env["RUSTC"] = str(FORK)
    if native:
        driver = config.get("driver_socket")
        worker = (root / "shared" / mode if driver else
                  DELIVERY / "client.py" if shared else root / "single" / mode)
        write(d / "config.json", dict(config, worker=worker, fault=fault, stale=stale))
        env.update(RUSTC_WRAPPER=str(DELIVERY / "wrapper.py"), DELIVERY_ATTEMPT=str(d))
        if driver:
            env.update(RUSTC_WRAPPER=str(config["driver_client"]), ITERATOR_SOCKET=driver)
        elif shared:
            env["TOKEN_SOCKET"] = shared
    project = config.get("project", root / "project")
    begin = time.monotonic_ns()
    run = subprocess.run([*BUILD, "--timings"] if timings else BUILD, cwd=project, env=env,
                         capture_output=True, timeout=90)
    end = time.monotonic_ns()
    (d / "cargo.out").write_bytes(run.stdout)
    (d / "cargo.err").write_bytes(run.stderr)
    events = list(map(json.loads, run.stdout.splitlines()))
    built = [r["target"]["name"].replace("-", "_") for r in events
             if r["reason"] == "compiler-artifact" and not r["fresh"]]
    # Cargo forwards rustc diagnostics as compiler-message events in JSON mode.
    diagnostics = [r["message"] for r in events if r["reason"] == "compiler-message"
                   and r["message"]["level"] == "error"]
    require(bool(run.returncode) == bool(error) and
            (not error or error.encode() in run.stderr or
             any(error in (msg.get("rendered") or msg["message"]) for msg in diagnostics)),
            (d, run.returncode, run.stderr[-2500:], diagnostics[:1]))
    require(set(built) == changed and len(built) == len(changed), (d, built, changed))
    sent = {p.stem for p in d.glob("*.dispatch")}
    expected = changed | ({"rustc_lexer"} if fault else {PACKAGE} if error else set())
    require(sent == (expected if native else set()), (d, sent, expected))
    for name in sent:
        check_dispatch(d / (name + ".dispatch"))
    deps = target / "release/deps"
    physical = int((d / "worker.out").exists())
    row = dict(mode=mode, shared=bool(shared or config.get("driver_socket") and native), wall_ns=end - begin, start_ns=begin, end_ns=end,
               exit=run.returncode, built=built, requests=physical, fault=fault, tag=tag)
    before_worker = {"host", "mir", "thir", "loan", "mono", "dependency", "stale-service",
                     "stale-schema", "syntax"}
    require(physical == int("rustc_lexer" in sent and fault not in before_worker), row)
    exe = target / "release" / PACKAGE
    if fault:
        require(not list(deps.glob("librustc_lexer-*")) and not exe.exists(), "fault published outputs")
        if native:
            row["failed"] = json.loads((d / "receipt.json").read_text())
            require(not row["failed"]["published"], row)
    elif physical:
        row.update(delivery.verify_object(d, deps, bodies=BODIES, iterator=True))
        invoke(d, "text", ["objcopy", "-O", "binary", "--only-section=.text",
                           d / "output.o", d / "native.bin"])
        code = (d / "native.bin").read_bytes()
        require(len(code) == row["worker"]["words"] * 4 > 0, "missing native text")
        row["text"] = sha(code)
    if not error:
        artifacts = [r["target"]["name"] for r in events if r["reason"] == "compiler-artifact"]
        require(set(artifacts) == UNITS and len(artifacts) == len(UNITS), artifacts)
        check_binary(d, exe, row, delta, edited, probe, measure)
    write(d / "sample.json", row)
    print(tag, built, physical, round(row["wall_ns"] / 1e6, 2), "ms", flush=True)
    return row


def screen(root, config, shared, report):
    modes = ["stock", "disabled", "cpu", "gpu"]
    rng = random.Random(102)
    name = "shared" if shared else "cold"
    rows = report[name] = []
    for i in range(4):
        group = {}
        for mode in rng.sample(modes, len(modes)):
            group[mode] = build(root, config, mode, f"{name}-{i}-{mode}", shared=shared.get(mode),
                                probe=i == 1 and mode in ("stock", "gpu"), measure=i > 0)
        require(group["cpu"]["normalized"] == group["gpu"]["normalized"], name)
        rows.append(group)
        write(root / "progress.json", report)
    print(name, {m: median(g[m]["wall_ns"] for g in rows[1:]) / 1e6 for m in modes}, flush=True)


def freshness(root, config, report):
    # The public BIAS belongs to bench_input, a sibling of the lexer.
    # Neither a no-op nor this edit may trigger the native worker.
    samples = report["freshness"] = {}
    seeds = report["cold"][1]
    modes = ("stock", "gpu")
    targets = {m: root / "targets" / seeds[m]["tag"] for m in modes}
    for mode in modes:
        row = samples["noop-" + mode] = build(root, config, mode, "noop-" + mode, changed=set(),
                                              target=targets[mode])
        require(row["binary"] == seeds[mode]["binary"], "no-op changed executable")
    delta = corpus.edit(root / "project", PACKAGE, "public")
    for mode in modes:
        row = samples["bias-" + mode] = build(root, config, mode, "bias-" + mode, delta=delta,
                                              changed={"bench_input", PACKAGE}, target=targets[mode])
        require(row["binary"] != seeds[mode]["binary"], "BIAS edit missed")
    fresh = samples["bias-fresh-stock"] = build(root, config, "stock", "bias-fresh-stock", delta=delta)
    require(fresh["output"] == samples["bias-gpu"]["output"], "BIAS differs from stock")
    write(root / "progress.json", report)


def edit_path(root, config, report, initial_text):
    # A separate path copy keeps registry bytes immutable. Cargo sees
    # the exact same library and executable paths throughout this edit.
    lib, _ = stock_graph.journey.prepare(root / "path")
    pristine = Path(config["lib"]).read_bytes()
    config = dict(config, project=root / "path/workspace", lib=lib)
    rows = report["journey"] = {}
    targets = {}
    for mode in ("stock", "gpu"):
        tag = "path-" + mode
        targets[mode] = root / "targets" / tag
        rows[tag] = build(root, config, mode, tag)
    original = rows["path-gpu"]["text"]
    require(original == initial_text, "registry vs path object drift")
    closure = ("if input.is_empty() {", "if input.len() <= 1 {")
    visibility = ("pub fn tokenize(", "pub(crate) fn tokenize(")
    for step, patch in (("edit", closure), ("revert", closure[::-1]),
                        ("breaking", visibility), ("repair", visibility[::-1])):
        delivery.tokens.replace(lib, *patch)
        broken = step == "breaking"
        edited = step == "edit"
        changed = {"rustc_lexer"} if broken else {"rustc_lexer", PACKAGE}
        error = "E0603" if broken else None
        ref = rows[step + "-fresh-stock"] = build(
            root, config, "stock", step + "-fresh-stock", error=error, edited=edited,
            changed=UNITS - {PACKAGE} if broken else UNITS)
        for mode, target in targets.items():
            tag = step + "-" + mode
            row = rows[tag] = build(root, config, mode, tag, changed=changed, target=target,
                                    error=error, edited=edited, probe=edited and mode == "gpu")
            if not broken:
                require(row["output"] == ref["output"], tag)
        device = rows[step + "-gpu"]
        require((device["text"] != original) == edited, (step, device["text"]))
        if edited:
            require(device["output"] != rows["path-gpu"]["output"], "edit missed at runtime")
            rows["edit-fresh-gpu"] = build(root, config, "gpu", "edit-fresh-gpu", edited=True)
        if step in ("edit", "revert"):
            reference = rows["edit-fresh-gpu" if edited else "path-gpu"]
            for key in ("text", "normalized", "output"):
                require(device[key] == reference[key], (step, key, "clean GPU reference mismatch"))
        write(root / "progress.json", report)
    for mode, target in targets.items():
        tag = "repair-noop-" + mode
        row = rows[tag] = build(root, config, mode, tag, changed=set(), target=target)
        require(row["binary"] == rows["repair-" + mode]["binary"], tag)
    require(lib.read_bytes() == pristine, "failed to restore stock lexer")
    return config


def journey(root, config, report):
    config = edit_path(root, config, report, report["cold"][1]["gpu"]["text"])
    lib, rows = config["lib"], report["journey"]
    # Exercise refusal without publishing anything from a failed session.
    previous = root / "attempts/path-gpu"
    for fault, message in (("stale-native", "stale-native archive member differs"),
                           ("stale-metadata", "stale-metadata differs"),
                           ("stale-embedded", "stale-embedded metadata differs"),
                           ("mir", "forbidden host query mir_built")):
        rows[fault] = build(root, config, "gpu", fault, changed={"unicode_xid", "bench_input"},
                            error=message, fault=fault, stale=previous)
    delivery.tokens.replace(lib, "Iterator<Item = Token> + '_", "Iterator<Item = Token> + 'static")
    for mode, error in (("stock", "lifetime may not live long enough"), ("gpu", "worker failed")):
        tag = "bound-" + mode
        rows[tag] = build(root, config, mode, tag, changed={"unicode_xid", "bench_input"}, error=error,
                          fault="bound")
    rejected = json.loads((root / "attempts/bound-gpu/worker.out").read_text())
    require(rejected["error"] == 95 and rejected["owner"] == 63 and not rejected["output_bytes"], rejected)
    rows["bound-gpu"]["worker"] = rejected


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="iterator-cargo-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    config = setup(root)
    info.update(workers=delivery.build_workers(root, ITERATOR / "worker.cu", HERE / "resident.cu"),
                baseline=config, command=BUILD)
    write(root / "identity.json", info)
    report = dict(sessions={})
    screen(root, config, {}, report)
    with contextlib.ExitStack() as stack:
        shared = {m: stack.enter_context(delivery.session(root, m, config["xid"], report["sessions"]))
                  for m in ("cpu", "gpu")}
        screen(root, config, shared, report)
    for mode, detail in report["sessions"].items():
        require([r["nonce"] for r in detail["requests"]] ==
                [group[mode]["receipt"]["nonce"] for group in report["shared"]], mode)
    require(len({g[m]["normalized"] for scope in ("cold", "shared")
                 for g in report[scope] for m in ("cpu", "gpu")}) == 1, "worker drift")
    report["trace"] = delivery.trace(root, report["cold"][1]["gpu"])
    freshness(root, config, report)
    journey(root, config, report)
    delivery.finish(root, report)


if __name__ == "__main__":
    main()
