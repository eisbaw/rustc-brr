"""Fresh and steady GX10 trials on an isolated checkout of the LPB1 experiment."""

from contextlib import contextmanager, ExitStack
from collections import Counter
import json
import os
from pathlib import Path
import random
import runpy
import shutil
from statistics import median
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tools"))
import control

# The candidate record includes absolute paths. Check the original prebuilt
# compiler at that path. The restored sources must match it independently.
cache = Path(os.environ["LEXER_CACHE"]).resolve()
# tree_digest treats a symlink as a link, so hash the physical source tree.
control.SOURCE = (cache / "control/rust").resolve(strict=True)
control.CANDIDATE = cache / "candidate/rust"
control.CANDIDATE_RUSTC = control.CANDIDATE / "build/host/stage1/bin/rustc"
native = runpy.run_path(str(HERE.parent / "lexer-service/run.py"))
from inputs import write, require, FORK, sha
import journey
from summarize import summarize

lib, cargo = native["lib"], native["cargo"]
clock = time.monotonic_ns
modes = journey.MODES


def checkout():
    require(
        not control.output("git", "status", "--porcelain", "--untracked-files=all"),
        "dirty clone",
    )
    require(
        not control.output("git", "status", "--porcelain", cwd=control.FORK),
        "dirty fork",
    )
    head = control.output("git", "rev-parse", "HEAD")
    pin = dict(control.inputs(), parent_revision=head)
    require(
        control.output("git", "rev-parse", "HEAD:candidates/resident-mir/rust")
        == pin["fork"]["revision"],
        "restored a different compiler",
    )
    write(control.CONTROL / "inputs.json", pin)
    return dict(
        parent=head,
        fork=pin["fork"]["revision"],
        bundle=sha((control.FORK.parent / "rust.bundle").read_bytes()),
        cache=cache,
        pristine=True,
        pin=pin,
    )


@contextmanager
def session(root, cfg, report, label, active):
    devices = sorted({mode.split("-")[1] for mode in active})
    entries = sorted({mode.split("-")[0] for mode in active})
    logs = root / "services" / label
    logs.mkdir(parents=True)
    state = report["pools"][label] = dict(tools=report["tools"], sessions={})
    with ExitStack() as stack:
        start = clock()
        sockets = {
            device: stack.enter_context(
                cargo.delivery.session(root, device, cfg["xid"], state["sessions"])
            )
            for device in devices
        }
        server = stack.enter_context(
            native["dispatch"](root, cfg, sockets, state, policies=entries, logs=logs)
        )
        state["startup_ns"] = clock() - start
        yield dict(cfg, driver=server), sockets, state["startup_ns"]
    calls = state["driver"]["requests"]
    sent = []
    for device, worker in state["sessions"].items():
        for q in worker["requests"]:
            folder = Path(q["output"]).parent
            config = json.loads((folder / "config.json").read_text())
            receipt = json.loads((folder / "receipt.json").read_text())
            key = q["nonce"] + "-" + device
            require(
                key in active
                and config["driver"] == server
                and config["socket"] == sockets[device]
                and q["nonce"] == config["policy"]
                and Path(config["worker"]).name == device
                and q["response"] == receipt["worker"]
                and Path(q["image"]) == folder / "input.qin"
                and Path(q["output"]) == folder / "native.o",
                folder,
            )
            for tag, pid in state["driver"]["processes"][key].items():
                if tag == "encode" and config["probe"]:
                    continue
                require(receipt[tag]["pid"] == pid, (folder, tag))
            sent.append((folder.name, receipt["ticket"], "published_ns" in receipt))
    require(
        Counter(sent) == Counter((x["folder"], x["ticket"], x["ok"]) for x in calls),
        label,
    )
    require(len(sent) > 0 and (label == "steady" or len(sent) == 1), label)


def screen(root, cfg, report, steady=None):
    phase = "steady" if steady else "cold"
    groups = report[phase] = []
    rng = random.Random(121)
    for i in range(4):
        rows = {}
        for mode in rng.sample(modes, len(modes)):
            label = f"{phase}-{i}-{mode}"
            startup = 0
            with ExitStack() as stack:
                params, shared = cfg, steady
                if not steady and "-" in mode:
                    params, shared, startup = stack.enter_context(
                        session(root, cfg, report, label, [mode])
                    )
                require(not (root / "targets" / label).exists(), label)
                row = journey.build(
                    root,
                    cargo,
                    params,
                    mode,
                    label,
                    shared=shared,
                    measure=i > 0,
                    traps=i == 1 and phase == "steady" and mode.endswith("-gpu"),
                )
                row["startup_ns"] = startup
                rows[mode] = row
        groups.append(rows)
        write(root / "progress.json", report)


def clients(root, report):
    # Use the actual products of Cargo, without another publication request.
    references = report["clients"] = {}
    for mode in ("stock", "resolved-gpu", "typed-gpu"):
        row = report["steady"][-1][mode]
        deps = root / "targets" / row["tag"] / "release/deps"
        (archive,) = deps.glob("librustc_lexer-*.rlib")
        (dep,) = deps.glob("libunicode_xid-*.rlib")
        d = root / "clients" / mode
        d.mkdir(parents=True)
        if mode != "stock":
            require(sha(archive.read_bytes()) == row["receipt"]["archive"], mode)
        shutil.copyfile(archive, d / "librustc_lexer.rlib")
        references[mode] = lib["clients"](d, dep, reference=references.get("stock"))


def edited(root, cfg, shared, report):
    # Use the established repair, no-op and deliberately broken deliveries.
    journey.edit(root, cargo, cfg, shared, report)
    path = root / "path"
    libpath = path / "rustc_lexer/src/lib.rs"
    original = libpath.read_bytes()
    config = dict(cfg, project=path / "workspace", lib=libpath)
    paired = report["primed"] = []
    rng = random.Random(212)
    for trial in range(3):
        targets = {m: root / "targets" / f"primed-{trial}-{m}" for m in modes}

        def group(step, edit=False, clean=False):
            rows = {}
            for mode in rng.sample(modes, len(modes)):
                label = f"{step}-{trial}-{mode}"
                target = None if clean else targets[mode]
                if not edit or clean:
                    require(not (target or root / "targets" / label).exists(), label)
                rows[mode] = journey.build(
                    root,
                    cargo,
                    config,
                    mode,
                    label,
                    shared=shared,
                    target=target,
                    edited=edit,
                    changed={"rustc_lexer", "compiler"}
                    if edit and not clean
                    else cargo.UNITS,
                )
            return rows

        prime = group("prime")
        cargo.delivery.tokens.replace(
            libpath, "if input.is_empty() {", "if input.len() <= 1 {"
        )
        delta = group("delta", True)
        fresh = group("clean-edit", True, True)
        libpath.write_bytes(original)
        for mode in modes:
            require(
                prime[mode]["output"] == prime["stock"]["output"]
                and delta[mode]["output"]
                == fresh[mode]["output"]
                == fresh["stock"]["output"]
                and delta[mode]["output"] != prime[mode]["output"],
                mode,
            )
            if "-" in mode:
                require(
                    prime[mode]["text"] != delta[mode]["text"] == fresh[mode]["text"],
                    mode,
                )
                for key in ("packet", "object"):
                    require(
                        delta[mode]["receipt"][key] == fresh[mode]["receipt"][key],
                        (mode, key),
                    )
        paired.append(dict(prime=prime, delta=delta, reference=fresh))
        write(root / "progress.json", report)
    report["edit_ms"] = {
        m: median(x["delta"][m]["elapsed_ns"] for x in paired) / 1e6 for m in modes
    }


def main():
    before = os.sched_getaffinity(0)
    identity = checkout()
    root, _ = lib["resolved"]["derive"]["setup"](
        HERE, panic="unwind", worker_subdir="shared"
    )
    _, report = lib["resolved"]["declarations"](root)
    os.sched_setaffinity(0, before)
    report.update(
        checkout=identity,
        pools={},
        command=cargo.BUILD,
        tools=native["service"]["build_tools"](root, {"pack": FORK}),
    )
    start = clock()
    cfg = cargo.setup(root)
    cfg.update(trailer=report["trailer"], schema=report["schema"])
    report.update(pin_ns=clock() - start, config=cfg)
    screen(root, cfg, report)
    with session(root, cfg, report, "steady", [m for m in modes if "-" in m]) as (
        params,
        shared,
        _,
    ):
        screen(root, params, report, shared)
        report["summary"] = summarize(report)
        print(report["summary"]["placement"], flush=True)
        edited(root, params, shared, report)
    clients(root, report)
    require(checkout() == identity, "checkout changed")
    write(root / "results.json", report)
    print(report["edit_ms"], flush=True)


if __name__ == "__main__":
    main()
