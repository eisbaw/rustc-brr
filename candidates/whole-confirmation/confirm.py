"""TASK-045. Frozen five-workload Cargo pairs, CPU controls and resident GPU worker."""
from contextlib import nullcontext
import json
import os
from pathlib import Path
import random
import sys
import tempfile
import time
import traceback

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "whole-batch"))
import resident
from resident import CLIENT, Service, graph, require, check, control
from graph import baseline, corpus, PACKAGE, SELECTED
import check_cargo
import confirmation
import confirmation_report as stats
import selected_model

SEED = 520023


def save(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def identity():
    current = control.preflight()
    current["candidate"] = control.verified_candidate(check.RUSTC, current["fork"])
    current["whole_sha256"] = resident.identity()["service"]
    return current


def policy(name, mode):
    if mode in ("stock", "disabled"):
        return mode
    require(name == PACKAGE and mode in ("llvm", "cold", "warm"), (name, mode))
    return "llvm" if mode == "llvm" else "gpu"


def verify_service(row, requests, stderr):
    receipts = [row["libraries"][name]["receipt"] for name in SELECTED]
    resident.verify(requests, stderr, receipts)
    require([r["magic"] for r in requests] == ["36555047", "37555047"], "wrong compiler")
    for request, receipt in zip(requests, receipts):
        require(row["start_us"] <= request["sent"] <= request["complete"] <= row["end_us"],
                "request outside Cargo")
        require(request["request"] == receipt["request"] and request["object"] == receipt["object"],
                "incorrect request ordering")
    row["physical"] = requests


def release(root, folder, name, mode, shared):
    role = policy(name, mode)
    worker = role == "gpu"
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        work, target = graph.workspace(Path(temp) / "trial")
        env = graph.env(target, role, CLIENT)
        command = corpus.build_command(name, "release")
        log = folder / "cargo"
        scope = Service(folder / "service") if mode == "cold" else nullcontext(
            shared if mode == "warm" else None)
        with scope as service:
            require(bool(service) == worker, "service activation mismatch")
            if service:
                env.update(service.env)
            start = time.monotonic_ns() // 1000
            row = baseline.invoke(command, work, env, log)
            end = time.monotonic_ns() // 1000
        row.update(cargo_ns=row["wall_ns"], start_us=start, end_us=end,
                   settings=graph.settings(role, CLIENT), gpu_calls=2 if worker else 0)
        if mode == "cold":
            row.update(service=service.stats, wall_ns=service.stats["elapsed_ns"])
        units = [m for m in map(json.loads, (folder / "cargo.jsonl").read_text().splitlines())
                 if m["reason"] == "compiler-artifact"]
        names = sorted(u["target"]["name"] for u in units)
        stderr = (folder / "cargo.stderr").read_text()
        require(name in names and not any(u["fresh"] for u in units)
                and not ("jobserver" in stderr), f"wrong graph or cache hit in {folder}")
        row["units"] = names
        if not worker:
            require("GPU receipt " not in stderr and "GPU resident " not in stderr,
                    "unwanted device activity")
        if name == PACKAGE:
            row.update(graph.inspect(log, target, role, reference=root / "capture" if worker else None,
                                     probes=folder if role in ("gpu", "llvm") else None))
            if mode == "cold":
                verify_service(row, service.rows(), stderr)
        else:
            require(not set(names).intersection(SELECTED), "unaccounted selected library")
        row.update(confirmation.native(target / "release" / name, *corpus.cases()[name]))
        return row


def collect(root, phase):
    """Emit every trial, including excluded warmups and failed attempts."""
    rng = random.Random(SEED)
    groups = {}
    scope = Service(root / "persistent", warm=True) if phase == "warm" else nullcontext()
    with scope as shared, (root / f"{phase}.jsonl").open("x", buffering=1) as log:
        for name, args in corpus.cases().items():
            selected = name == PACKAGE
            if (phase == "warm" and not selected) or (phase == "developer" and selected):
                continue
            scenarios = baseline.SCENARIOS[1:] if phase == "developer" else ("release",)
            for scenario in scenarios:
                modes = ["stock", "disabled"]
                if selected:
                    modes = ["stock", "warm"] if shared else [*modes, "llvm", "cold"]
                key = name if scenario == "release" else f"{name}-{scenario}"
                rounds = groups[key] = []
                for i, order in enumerate(confirmation.orders(rng, modes)):
                    group = {}
                    for mode in order:
                        folder = root / f"{phase}-{key}-{i}-{mode}"
                        folder.mkdir()
                        row = dict(name=name, scenario=scenario, mode=mode, iteration=i,
                                   folder=folder.name, load=os.getloadavg())
                        try:
                            if scenario == "release":
                                row.update(release(root, folder, name, mode, shared))
                                ref = group or (rounds and rounds[0])
                                if ref:
                                    require(row["units"] == next(iter(ref.values()))["units"],
                                            "Cargo graph changed")
                            else:
                                # Same fork, no selection for any of the four CPU-only graphs.
                                role = "stock" if mode == "stock" else "fork"
                                row.update(confirmation.developer(folder, name, *args, role, scenario, i))
                        except (Exception, SystemExit):
                            row["failure"] = traceback.format_exc()
                            raise
                        finally:
                            print(json.dumps(row), file=log)
                        group[mode] = row
                    rounds.append(group)
                print(phase, key, time.ctime(), flush=True)
    if phase == "warm":
        # Read only after wait4, so the service has flushed its last receipt.
        requests = shared.rows()
        require(len(requests) == 2 * len(groups[PACKAGE]), "persistent count")
        for i, group in enumerate(groups[PACKAGE]):
            row = group["warm"]
            verify_service(row, requests[i*2:i*2+2], (root / row["folder"] / "cargo.stderr").read_text())
        save(root / "persistent.json", dict(stats=shared.stats, requests=requests))
    return groups


def summarize(root, cold, warm, developer):
    rng = random.Random(SEED)
    packages = {name: stats.fold(rows, "cold" if name == PACKAGE else "disabled", rng)
                for name, rows in cold.items()}
    active = stats.fold(warm[PACKAGE], "warm", rng)
    result = dict(cold=packages, persistent_compiler=active, suite=stats.suite(packages, rng),
                  persistent_suite=stats.suite({**packages, PACKAGE: active}, rng),
                  developer={name: stats.fold(rows, "disabled", rng)
                             for name, rows in developer.items()})
    result["compiler_contribution"] = packages[PACKAGE]["speedup"]["median"] ** (1 / len(packages))
    result["build_pass"] = result["suite"]["ci95"][0] >= 2
    result["quality_pass"] = all(row["runtime_ratio"]["ci95"][1] <= 1.05
                                 for row in packages.values())
    save(root / "results.json", result)
    print(result["suite"], result["persistent_suite"], flush=True)


def run(root):
    original = json.loads((root / "identity.json").read_text())
    worker = resident.identity()
    check.unicode_source("rustc_lexer", "0.1.0")
    check.unicode_source("unicode-xid", "0.2.6")
    require(not any(k.startswith(("GPU_", "RUSTC_GPU_")) for k in os.environ),
            "clear ambient compiler settings")
    save(root / "policy.json", dict(seed=SEED, jobs=corpus.JOBS, worker=worker,
         snapshot=baseline.snapshot(), cases=corpus.cases(), cargo_home=str(baseline.check_cargo_config(root)),
         settings=graph.settings("gpu", CLIENT), slots=2, rustflags="", repetitions=baseline.REPETITIONS))
    print("activation and rejection", flush=True)
    save(root / "controls.json", dict(activation=check_cargo.activation(root),
         rejected=check_cargo.rejected(root), edits=check_cargo.edits(root)))
    print("profile controls", flush=True)
    save(root / "profile.json", {mode: selected_model.profile(root, mode) for mode in ("stock", "llvm")})
    cold = collect(root, "cold")
    warm = collect(root, "warm")
    developer = collect(root, "developer")
    require(identity() == original and resident.identity() == worker, "identity changed during sampling")
    baseline.check_cargo_config(root)
    summarize(root, cold, warm, developer)
    save(root / "finished.json", baseline.snapshot())


if __name__ == "__main__":
    root = check.begin("whole-confirmation-")
    try:
        run(root)
    except (Exception, SystemExit):
        (root / "failure.log").write_text(traceback.format_exc())
        raise
    print(root / "results.json")
