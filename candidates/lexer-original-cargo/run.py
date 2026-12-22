"""Fresh Cargo builds with the original lexer MIR and an unmodified stock client."""

import argparse
import json
import os
from pathlib import Path
import runpy
import shutil
import sys
import time

HERE = Path(__file__).resolve().parent
REPLAY = HERE.parent / "lexer-replay"
sys.path.insert(0, str(REPLAY))
replay = runpy.run_path(str(REPLAY / "run.py"))
from inputs import FORK, require, sha, write
import journey

cargo, lib = replay["cargo"], replay["lib"]
modes = journey.MODES


def prepare(development, *, candidate=HERE):
    identity = {"pristine": False} if development else replay["checkout"]()
    before = os.sched_getaffinity(0)
    try:
        root, _ = lib["resolved"]["derive"]["setup"](
            candidate, panic="unwind", worker_subdir="shared"
        )
        _, report = lib["resolved"]["declarations"](root)
    finally:
        os.sched_setaffinity(0, before)
    report.update(
        checkout=identity,
        pools={},
        command=cargo.BUILD,
        cpus=sorted(before),
        tools=replay["native"]["service"]["build_tools"](root, {"pack": FORK}),
    )
    start = time.monotonic_ns()
    cfg = cargo.setup(root)
    cfg.update(original_mir=True, trailer=report["trailer"], schema=report["schema"])
    report.update(pin_ns=time.monotonic_ns() - start, config=cfg)
    return root, cfg, report


def clients(root, report):
    # Recompile against Cargo's closed archive. No dispatch occurs in these tests.
    results = report["clients"] = {}
    for mode in ("stock", "resolved-gpu", "typed-gpu"):
        row = report["steady"][-1][mode]
        deps = root / "targets" / row["tag"] / "release/deps"
        (archive,) = deps.glob("librustc_lexer-*.rlib")
        (dep,) = deps.glob("libunicode_xid-*.rlib")
        d = root / "clients" / mode
        d.mkdir(parents=True)
        shutil.copyfile(archive, d / "librustc_lexer.rlib")
        record = results[mode] = lib["clients"](d, dep)
        if mode == "stock":
            continue
        require(record["archive"] == row["receipt"]["archive"], mode)
        for tag in ("multi", "novel"):
            # Multi checks all 157 events, including four unwind and Drop cases.
            require(
                record[tag]["stream"] == results["stock"][tag]["stream"], (mode, tag)
            )
            require(record[tag]["instances"], (mode, tag, "missing generic codegen"))
        record["traps"] = [
            cargo.require_trap(d / "exe-multi", d / f"trap-{n}", f"gpu_rust_{n}")
            for n in (40, 45, 49)
        ]
        cargo.escape(d, deps)


def product(target):
    deps = target / "release/deps"
    (archive,) = deps.glob("librustc_lexer-*.rlib")
    return dict(
        archive=sha(archive.read_bytes()),
        metadata=sha(archive.with_suffix(".rmeta").read_bytes()),
    )


def leaf(root, cfg, shared, report):
    # The dependency trials rewrote lib.rs after the earlier no-op. Prime
    # separate targets at its current timestamp before touching the client.
    path = root / "path"
    libpath = path / "rustc_lexer/src/lib.rs"
    project = path / "workspace"
    source = project / "compiler/src/main.rs"
    original = source.read_bytes()
    config = dict(cfg, lib=libpath, project=project)
    targets = {mode: root / "targets" / ("leaf-base-" + mode) for mode in modes}
    bases = report["leaf_base"] = {}
    for mode, target in targets.items():
        require(not target.exists(), target)
        base = bases[mode] = journey.build(
            root, cargo, config, mode, target.name, shared=shared, target=target
        )
        require(base["binary"] == report["edits"]["noop"][mode]["binary"], mode)
    before = {mode: product(t) for mode, t in targets.items()}
    rows = report["leaf"] = {}
    bias = cargo.corpus.edit(project, "compiler", "leaf")
    for mode, target in targets.items():

        def build(step, changed, *, fresh=False):
            label = f"{step}-{mode}"
            out = root / "targets" / label if fresh else target
            require(out.exists() != fresh, out)
            row = journey.build(
                root,
                cargo,
                dict(config, bias=bias),
                mode,
                label,
                shared=shared,
                changed=changed,
                target=out,
            )
            row.update(product(out), source=sha(source.read_bytes()))
            return row

        change = build("consumer", {"compiler"})
        fresh = build("clean-consumer", cargo.UNITS, fresh=True)
        require(
            change["output"] == fresh["output"]
            and change["binary"] == fresh["binary"]
            and change["binary"] != report["edits"]["noop"][mode]["binary"],
            (mode, "consumer"),
        )
        for key in ("archive", "metadata"):
            require(change[key] == before[mode][key] == fresh[key], (mode, key))
        rows[mode] = dict(change=change, fresh=fresh)
    source.write_bytes(original)
    for mode, target in targets.items():
        restore = journey.build(
            root,
            cargo,
            config,
            mode,
            f"undo-consumer-{mode}",
            shared=shared,
            target=target,
            changed={"compiler"},
        )
        prime = report["primed"][0]["prime"][mode]
        require(
            restore["binary"]
            == report["edits"]["repair"][mode]["binary"]
            == prime["binary"]
            and restore["output"] == prime["output"]
            and before[mode] == product(target),
            (mode, "repair"),
        )
        if "-" in mode:
            repair = report["edits"]["repair"][mode]["receipt"]
            for key, digest in before[mode].items():
                require(digest == repair[key] == prime["receipt"][key], (mode, key))
        rows[mode]["restore"] = restore


def reconcile(root, report):
    # Replay.session pairs every native response with its receipt and compiler.
    # Also require exactly one such pair for each actual lexer dispatch.
    calls = [
        r["folder"]
        for pool in report["pools"].values()
        for r in pool["driver"]["requests"]
    ]
    expected = []
    noop = 0
    attempts = root / "attempts"
    for path in attempts.glob("*/sample.json"):
        row = json.loads(path.read_text())
        d = path.parent
        native = "-" in row["mode"]
        selected = native and "rustc_lexer" in row["dispatch"]
        require(selected == ("receipt" in row) == (d / "receipt.json").exists(), d)
        if selected:
            expected.append(d.name)
        if d.name.startswith("noop-"):
            require(not row["rebuilt"] and not row["dispatch"] and not selected, d)
            noop += 1
    require(sorted(calls) == sorted(expected), "unaccounted native requests")
    require(noop == len(modes), "incomplete no-op coverage")
    report.update(
        native_requests=len(calls),
        noop_builds=noop,
        noop_requests=sum(n.startswith("noop-") for n in calls),
    )
    for trial in report["primed"]:
        for mode, delta in trial["delta"].items():
            ref = trial["reference"][mode]
            require(delta["binary"] == ref["binary"], (mode, "stale consumer"))
            if "-" in mode:
                require(delta["import"] == ref["import"], (mode, "stale lexer"))


def main(development):
    root, cfg, report = prepare(development)
    replay["screen"](root, cfg, report)
    with replay["session"](
        root, cfg, report, "steady", [m for m in modes if "-" in m]
    ) as (
        params,
        shared,
        _,
    ):
        replay["screen"](root, params, report, shared)
        summary = report["summary"] = replay["summarize"](report)
        for phase in ("steady", "cold"):
            for mode in modes:
                stats = summary[phase][mode]
                stats["reached_10x"] = sum(
                    p["speedup_vs_stock"] >= 10 for p in stats["pairs"]
                )
        print(summary["placement"], flush=True)
        replay["edited"](root, params, shared, report)
        leaf(root, params, shared, report)
    clients(root, report)
    from memory import profile

    profile(root, cfg, report, replay)
    reconcile(root, report)
    if not development:
        require(replay["checkout"]() == report["checkout"], "checkout changed")
    write(root / "results.json", report)
    print(root / "results.json", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", action="store_true")
    main(parser.parse_args().development)
