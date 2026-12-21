"""Fast, reproducible candidate selection. No confirmation or build-speed gate."""

from contextlib import ExitStack
from pathlib import Path
from statistics import median
import csv
import json
import os
import random
import struct
import subprocess
import sys
import tempfile
import traceback

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "source-confirmation"))
import suite
import release as r
from release import require, save, flat, graph, corpus, check

WORKER = HERE.parents[1] / "runs/performance-screen"
TRIALS = 13
MASK = suite.MASK
SEED = 6307


def capture(root):
    """Use the ordinary single CUDA compiler for the objects actually linked by rustc."""
    paths = {}
    manifest = {}
    for package in ("tiny", "args-cli", "generic"):
        folder = root / package
        work, _ = graph.workspace(folder)
        r.capture_edit(folder / "device", work, package, MASK)
        corpus.check_output(folder / "device/target/release" / package, *corpus.cases()[package])
        for name in suite.SELECT[package]:
            if name == r.tiny.LIB:
                continue
            path = paths[name] = folder / "device" / name
            data = (path / "request").read_bytes()
            reply = (path / "reply").read_bytes()
            magic, words, items, ops, cgus, _ = struct.unpack_from("<4s5I", data)
            require(magic == b"GPU7" and words * 4 == len(data), path)
            require(struct.unpack("<QQ", reply[-16:]) ==
                    (int(graph.fingerprint(data), 16), int(graph.fingerprint(reply[:-16]), 16)), path)
            env = dict(check.env_for(path), GPU_SSA_MASK=str(MASK))
            cpu = subprocess.run([flat.FLAT], input=data, capture_output=True, env=env, check=True)
            require(cpu.stdout == reply, f"CPU compiler mismatch: {path}")
            manifest[name] = dict(upload=len(data), items=items, ops=ops, cgus=cgus & 0x7fffffff,
                                  elf=len(reply)-16, digest=r.sha(reply[:-16]))
    save(root / "captures.json", manifest)
    return paths


def backend(root, paths, native):
    # Negative control before accepting any result.
    bad = root / "mutation"
    bad.mkdir()
    (bad / "request").symlink_to(paths["tiny"] / "request")
    reply = bytearray((paths["tiny"] / "reply").read_bytes())
    reply[0] ^= 1
    (bad / "reply").write_bytes(reply)
    check.run(bad, [WORKER, "1", bad], reject="wrong GPU ELF")
    independent = ["tiny", "pico_args", "itertools"]
    mixed = list(paths)
    batches = dict(single=["generic"], independent=independent, mixed=mixed,
                   descending=sorted(mixed, key=lambda n: -(paths[n] / "request").stat().st_size), repeated=mixed * 4)
    save(root / "bursts.json", batches)
    for name, crates in batches.items():
        folder = root / name
        folder.mkdir()
        check.run(folder, [WORKER, str(TRIALS), *(paths[c] for c in crates)])
        setup = (folder / "stderr").read_text()
        require(f"native={native} " in setup, "stale CUDA screen")
        with (folder / "stdout").open() as f:
            rows = list(csv.DictReader(f))
        ranking = []
        for schedule in ("serial", "streams", "padded", "compact"):
            for pointers in ("0", "1"):
                group = [v for v in rows if v["schedule"] == schedule and v["pointers"] == pointers]
                require([int(v["trial"]) for v in group] == list(range(TRIALS+2)), group)
                us = median(int(v["wall_us"]) for v in group[1:-1])
                ranking.append((us, schedule, pointers, round(1e6*len(crates)/us), group[-1]["overlap"]))
        print(name, setup.strip(), sorted(ranking), flush=True)


def cargo(root):
    """Separate natural Cargo arrivals from the deliberate burst replay."""
    host = "aarch64-unknown-linux-gnu"
    lld = HERE.parent / f"resident-mir/rust/build/{host}/stage0/lib/rustlib/{host}/bin/gcc-ld/ld.lld"
    version = subprocess.check_output([lld, "--version"], text=True).strip()
    require(version.startswith("LLD "), version)
    save(root / "lld.json", dict(path=str(lld), version=version, digest=r.sha(lld.read_bytes())))
    parallel = {"RUSTC_GPU_FRONTEND": "4", "RUSTC_GPU_RANK": "1"}
    modes = {
        "stock": ("stock", None),
        "disabled": ("disabled", None),
        "frontend": ("disabled", {"RUSTC_GPU_FRONTEND": "4"}),
        "ranked": ("disabled", parallel),
        "llvm": ("llvm", None),
        "cpu": ("cpu", None),
        "gpu": ("gpu", None),
        "gpu_ranked": ("gpu", parallel),
        "stock_lld": ("stock", None),
        "gpu_ranked_lld": ("gpu", parallel),
    }
    rng = random.Random(SEED)
    with ExitStack() as stack, (root / "cargo.jsonl").open("x", buffering=1) as log:
        services = {
            k: stack.enter_context(r.Service(root / f"daemon-{k}", warm=True, executable=v))
            for k, v in flat.WORKERS.items()
        }
        for name in ("compiler", "generic"):
            results = {label: [] for label in modes}
            units = None
            for i in range(2):
                for label in rng.sample(list(modes), len(modes)):
                    mode, prep = modes[label]
                    folder = root / f"{name}-{i}-{label}"
                    row = dict(name=name, label=label, trial=i, load=os.getloadavg())
                    try:
                        with tempfile.TemporaryDirectory(dir=root) as tmp:
                            work, target = graph.workspace(Path(tmp) / "source")
                            row.update(r.build(folder, work, target, name, mode, suite.SELECT[name],
                                               MASK, {}, services.get(mode), preparation=prep,
                                               lld=lld if label.endswith("_lld") else None))
                        if units is None:
                            units = row["units"]
                        require(units == row["units"], "different Cargo dependency graph")
                        results[label].append(round(row["wall_ns"]/1e6, 2))
                    except (Exception, SystemExit):
                        row["failure"] = traceback.format_exc()
                        raise
                    finally:
                        print(json.dumps(row), file=log)
            print(name, sorted(results.items(), key=lambda p: median(p[1])), flush=True)
    save(root / "startup.json", {k: v.stats for k, v in services.items()})


def main():
    os.sched_setaffinity(0, flat.CPUS)
    require(os.sched_getaffinity(0) == flat.CPUS, "CPU affinity")
    require(not any(k.startswith(("GPU_", "RUSTC_GPU_")) for k in os.environ), "ambient GPU overrides")
    root = check.begin("performance-screen-")
    try:
        workers = flat.identity()
        save(root / "policy.json", dict(seed=SEED, trials=TRIALS, jobs=corpus.JOBS, mask=MASK,
                                       workers=workers, affinity=sorted(flat.CPUS),
                                       screen=r.sha(WORKER.read_bytes())))
        backend(root, capture(root), workers["native"])
        cargo(root)
    except (Exception, SystemExit):
        (root / "failure").write_text(traceback.format_exc())
        raise


if __name__ == "__main__":
    main()
