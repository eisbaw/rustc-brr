"""Measure resident compiler drivers on the unmodified four-crate graph."""
from contextlib import ExitStack
import json
from pathlib import Path
import random
import shutil
from statistics import median
import tempfile

from service import build_tools, cargo, clock, control, FORK, require, session, sha, write


def first(root, mode, stack, config, info, report):
    record = report["drivers"][mode] = {}
    start = clock()
    driver = stack.enter_context(session(root, mode, config, info, record))
    row = cargo.build(root, driver.config, mode, "first-" + mode)
    record.update(first=row, through_cargo_ns=row["end_ns"] - start)
    print("first", mode, record["through_cargo_ns"] / 1e6, "ms including startup")
    return driver


def screen(root, drivers, config, previous, report):
    # The first measured groups run only after an extra warm-up for every
    # participant. Each trial has a distinct empty target and submitted input.
    policies = dict(stock=("stock", config, None), disabled=("disabled", config, None),
                    previous=("gpu", config, previous),
                    cpu=("cpu", drivers["cpu"].config, None),
                    gpu=("gpu", drivers["gpu"].config, None))
    groups = report["groups"] = []
    rng = random.Random(105)
    for i in range(4):
        rows = {}
        for label in rng.sample(list(policies), len(policies)):
            mode, cfg, sock = policies[label]
            rows[label] = cargo.build(root, cfg, mode, f"{i}-{label}", shared=sock,
                                      probe=i == 1 and label in ("stock", "gpu"), measure=i > 0)
        for key in ("image", "normalized", "text"):
            values = [rows[k][key] for k in ("previous", "gpu", "cpu")]
            require(len(set(values)) == 1, (key, values))
        groups.append(rows)
        write(root / "progress.json", report)
    report["ratios"] = [r["gpu"]["wall_ns"] / r["previous"]["wall_ns"] for r in groups[1:]]
    print("paired 105/102", report["ratios"], median(report["ratios"]))
    print("steady ms", {k: median(g[k]["wall_ns"] for g in groups[1:])/1e6 for k in policies})


def diagnostics(root, config, report):
    # Profile replay is separate from the timed processes. Match the exact
    # typed frame and normalized native output before interpreting its trace.
    sample = report["direct"] = cargo.build(root, config, "gpu", "direct")
    resident = report["groups"][1]["gpu"]
    for key in ("image", "normalized", "text"):
        require(sample[key] == resident[key], (key, "resident and one-shot mismatch"))
    report["trace"] = cargo.delivery.trace(root, sample)
    report["mir"] = cargo.build(root, config, "gpu", "mir", fault="mir",
                                 changed={"bench_input", "unicode_xid"},
                                 error="forbidden host query mir_built")


def challenge(root, driver, report):
    # Challenge an actual reply and require repair in the same processes.
    changed = {"bench_input", "unicode_xid"}
    previous = root / "attempts/1-gpu"
    data = report["challenges"] = {}
    data["crossed"] = cargo.build(root, driver.config, "gpu", "crossed", changed=changed,
                                  fault="crossed", stale=previous, error="wrong native response")
    require("encode" not in data["crossed"]["failed"]["commands"], "accepted crossed response")
    data["retry"] = cargo.build(root, driver.config, "gpu", "retry")
    require(data["retry"]["normalized"] == report["groups"][1]["gpu"]["normalized"], "retry")
    # Replace the executable on disk while the original instance is live.
    # Both files are private products in this trial's isolated directory.
    worker = driver.worker
    saved = worker.with_suffix(".original")
    worker.rename(saved)
    try:
        shutil.copyfile(worker.with_name("cpu"), worker)
        worker.chmod(0o755)
        data["replacement"] = sha(worker.read_bytes())
        require(data["replacement"] != driver.binding["worker"], "replacement ineffective")
        data["stale"] = cargo.build(root, driver.config, "gpu", "stale-service",
                                    changed=changed, fault="stale-service", error="stale driver service")
        require(not data["stale"]["failed"]["commands"], "used stale compiler")
    finally:
        saved.replace(worker)


def verify(root, report):
    for mode, driver in report["drivers"].items():
        tickets = set()
        for row in driver["requests"]:
            d = root / "attempts" / row["tag"]
            rec = json.loads((d / "receipt.json").read_text())
            require(rec["ticket"] not in tickets and rec["ticket"] == row["ticket"], row)
            tickets.add(rec["ticket"])
            require(rec["generation"] == driver["generation"], rec)
            if row["tag"] == "stale-service":
                continue
            processes = driver["processes"].copy()
            if row["tag"] == "crossed":
                del processes["encode"]
            require(rec["processes"] == processes, rec)
            identity = rec["generation"] + rec["ticket"] + rec["nonce"] + sha((d / "input.qin").read_bytes())
            require(sha(identity.encode()) == rec["request"], "wrong input or nonce")
            require(rec["published"] == (row["tag"] != "crossed"), row)
        require(len(tickets) >= 5, mode)
    previous = report["previous"]["gpu"]["requests"]
    require([r["nonce"] for r in previous] ==
            [r["previous"]["receipt"]["nonce"] for r in report["groups"]], "previous service")


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="iterator-driver-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    config = cargo.setup(root)
    info.update(tools=build_tools(root), baseline=config, command=cargo.BUILD,
                workers=cargo.delivery.build_workers(root, cargo.ITERATOR / "worker.cu",
                                                     cargo.HERE / "resident.cu"))
    write(root / "identity.json", info)
    report = dict(drivers={}, previous={})
    with ExitStack() as stack:
        drivers = {mode: first(root, mode, stack, config, info, report) for mode in ("gpu", "cpu")}
        with cargo.delivery.session(root, "gpu", config["xid"], report["previous"]) as sock:
            screen(root, drivers, config, sock, report)
        diagnostics(root, config, report)
        cargo.edit_path(root, drivers["gpu"].config, report, report["groups"][1]["gpu"]["text"])
        challenge(root, drivers["gpu"], report)
        verify(root, report)
    cargo.delivery.finish(root, report)


if __name__ == "__main__":
    main()
