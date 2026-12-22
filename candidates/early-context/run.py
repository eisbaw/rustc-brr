"""TASK-072. Charge complete service lifetimes to independent clean Cargo builds."""

import json
import os
from pathlib import Path
import random
import shutil
import sys
import tempfile
import time
import traceback
from itertools import permutations
from statistics import median

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "source-confirmation"))
import suite
import release
import confirm
from release import CLIENT, Service, baseline, check, corpus, flat, graph, require, save

POLICIES = ("early", "deferred", "persistent")
BUILDS = 3
CASES = {name: corpus.cases()[name] for name in ("generic", "compiler")}


def now():
    return time.monotonic_ns() // 1000  # same Linux steady clock and units as ipc::now()


def invoke(service, digest, folder, name, work, target):
    """Time the common command through execution, checking identity even for a no-op."""
    command_us = now()
    service.check_identity()
    require(service.digest == digest, "worker differs from pinned executable")
    env = (graph.env(target, "gpu", CLIENT) if name == graph.PACKAGE
           else release.generic.environment(target, CLIENT, suite.MASK))
    env.update(service.env)
    start_us = now()
    row = baseline.invoke(corpus.build_command(name, "release"), work, env, folder / "cargo")
    end_us = now()
    corpus.check_output(target / "release" / name, *CASES[name])
    row.update(command_us=command_us, start_us=start_us, end_us=end_us, checked_us=now())
    return row


def verify(name, row, folder, work, target, events):
    """Check cold artifacts and physical submissions after shutdown, outside timing."""
    require(len(events) == 2, f"{folder}: expected two physical requests")
    log = folder / "cargo"
    stderr = log.with_suffix(".stderr").read_text()
    require("jobserver" not in stderr, folder)
    if name == graph.PACKAGE:
        row.update(graph.inspect(log, target, "gpu"))
        confirm.verify_service(row, events, stderr)
    else:
        units = [m for m in map(json.loads, log.with_suffix(".jsonl").read_text().splitlines())
                 if m["reason"] == "compiler-artifact"]
        release.generic.verify_units(units)
        row.update(events=events)
        release.verify(row, folder, work, target, name, "gpu", suite.SELECT[name], suite.MASK, {})
    for event in events:
        require(row["start_us"] <= event["sent"] <= event["accepted"] <= event["received"]
                <= event["begin"] <= event["complete"] <= event["finish"] <= row["end_us"],
                f"{folder}: event outside Cargo {event}")
    return dict(binary=row["binary"], work=[
        {key: event[key] for key in ("magic", "flags", "request", "upload", "object", "elf")}
        for event in events
    ])


def trial(folder, policy, name, digest, reference):
    """Use a fresh worker per policy and block, including a real series for persistence."""
    count = BUILDS if policy == "persistent" else 1
    mode = "deferred" if policy == "deferred" else "live"
    folder.mkdir()
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        jobs = []
        for i in range(count):
            directory = folder / str(i)
            directory.mkdir()
            jobs.append((directory, name, *graph.workspace(Path(temp) / str(i))))
        start = now()
        with Service(folder / "service", mode=mode, warm=policy == "persistent") as service:
            rows = [invoke(service, digest, *job) for job in jobs]
        stop = now()
        stats = service.stats
        events = service.rows()
        require(len(events) == 2 * count and stats["mode"] == mode, folder)
        for i, (directory, _, work, target) in enumerate(jobs):
            proof = verify(name, rows[i], directory, work, target, events[2*i:2*i+2])
            require(proof == reference.setdefault(name, proof), f"{folder}: work or program changed")
        begin, ready = stats["begin_us"], stats["ready_us"]
        first = events[0]
        require(start <= begin < ready <= first["accepted"], f"{folder}: startup order")
        require((first["sent"] <= begin) == (policy == "deferred"), f"{folder}: trigger order")
        require(policy != "persistent" or ready <= rows[0]["command_us"], "cold persistent run")
        setup = rows[0]["command_us"] - start
        teardown = stop - rows[-1]["checked_us"]
        return dict(start_us=start, stop_us=stop, service=stats, builds=rows, times_us=dict(
            total=stop-start, per_build=(stop-start)/count, setup=setup, teardown=teardown,
            init=ready-begin, ready=ready-start, first_send=first["sent"]-start,
            first_wait=first["begin"]-first["sent"], first_reply=first["finish"]-start,
            ready_to_reply=first["finish"]-ready, cargo_exit=rows[0]["end_us"]-start,
            checked=rows[0]["checked_us"]-start))


def controls(root, digest):
    """Stop while deferred, then replace a serving executable behind the same path."""
    root.mkdir()
    with Service(root / "unused", mode="deferred") as unused:
        unused.check_identity()
    require(unused.stats.get("idle"), "unused deferred service initialized")
    results = dict(unused=unused.stats)
    with tempfile.TemporaryDirectory(dir=root) as temp:
        work, target = graph.workspace(Path(temp) / "copy")
        worker = shutil.copy2(check.WORKER, Path(temp) / "worker")
        with Service(root / "daemon", executable=worker) as service:
            for label in ("prime", "noop", "replaced"):
                folder = root / label
                folder.mkdir()
                if label == "replaced":
                    worker.rename(worker.with_suffix(".old"))
                    shutil.copy2(flat.FLAT, worker)
                    results[label] = release.tiny.reject(
                        lambda: invoke(service, digest, folder, "compiler", work, target),
                        "resident compiler replaced")
                    require(not list(folder.iterdir()), "started Cargo despite stale service")
                    continue
                row = invoke(service, digest, folder, "compiler", work, target)
                if label == "prime":
                    verify("compiler", row, folder, work, target, service.completed(2))
                else:
                    row.update(graph.inspect(folder / "cargo", target, "gpu", rebuilt=set()))
                    require(row["binary"] == results["prime"]["binary"], "no-op changed program")
                results[label] = row
        require(len(service.rows()) == 2, "no-op submitted")
    save(root / "controls.json", results)


def summarize(groups):
    """Predict reuse from charged setup and teardown plus the measured cost per build."""
    medians = {mode: {k: median(g[mode][k] for g in groups) for k in groups[0][mode]}
               for mode in POLICIES}
    saving = median(g["deferred"]["total"] - g["early"]["total"] for g in groups)
    threshold = medians["deferred"]["init"] / 2
    persistent = [g["persistent"] for g in groups]
    fixed = median(p["setup"] + p["teardown"] for p in persistent)
    repeat = median((p["total"] - p["setup"] - p["teardown"]) / BUILDS for p in persistent)
    reuse = {}
    for mode in ("early", "deferred"):
        marginal = medians[mode]["total"] - repeat
        reuse[mode] = int(fixed // marginal) + 1 if marginal > 0 else None
    return dict(median_us=medians, paired_saving_us=saving, half_init_us=threshold,
                reaches_half=saving >= threshold, persistent_fixed_us=fixed,
                persistent_repeat_us=repeat, break_even_builds=reuse)


def run(root):
    workers = flat.identity()
    digest = workers["service"]
    policy = dict(seed=suite.SEED, workers=workers, jobs=corpus.JOBS, affinity=sorted(flat.CPUS),
                  cases=CASES, selection={n: suite.SELECT[n] for n in CASES},
                  mask=dict(generic=suite.MASK, compiler=None), persistent_builds=BUILDS,
                  cargo_home=str(baseline.check_cargo_config(root)), snapshot=baseline.snapshot())
    save(root / "policy.json", policy)
    controls(root / "controls", digest)
    rng = random.Random(suite.SEED)
    summary, reference = {}, {}
    with (root / "samples.jsonl").open("x", buffering=1) as log:
        for name in CASES:
            orders = list(permutations(POLICIES))
            rng.shuffle(orders)
            groups = []
            for block, order in enumerate([POLICIES, *orders]):
                group = {}
                for mode in order:
                    folder = root / f"{name}-{block}-{mode}"
                    row = trial(folder, mode, name, digest, reference)
                    print(json.dumps(dict(name=name, block=block, mode=mode, **row)), file=log)
                    group[mode] = row["times_us"]
                print(name, block, {k: v["per_build"] for k, v in group.items()}, flush=True)
                if block:
                    groups.append(group)
            summary[name] = summarize(groups)
            print(name, summary[name], flush=True)
    require(suite.identity() == json.loads((root / "identity.json").read_text())
            and flat.identity() == workers, "inputs changed")
    save(root / "results.json", dict(summary=summary, reference=reference))
    save(root / "finished.json", baseline.snapshot())


if __name__ == "__main__":
    os.sched_setaffinity(0, flat.CPUS)
    require(os.sched_getaffinity(0) == flat.CPUS, "affinity")
    require(not any(k.startswith(("GPU_", "RUSTC_GPU_")) for k in os.environ), "ambient GPU overrides")
    destination = check.begin("early-context-")
    try:
        run(destination)
    except (Exception, SystemExit):
        (destination / "failure.log").write_text(traceback.format_exc())
        raise
