"""Small live Cargo scheduling experiment, with separate forced socket bursts."""
from collections import Counter
from contextlib import ExitStack, nullcontext
import json
import os
from pathlib import Path
import random
import struct
import sys
import traceback

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "source-confirmation"))
import suite
import release as r
from release import CLIENT, Service, baseline, corpus, flat, graph, check, require, save, sha
import graphs
import resident
import probes

WORKER = check.WORKER.with_name("stage-service")
MODES = ["serial", "streams", "padded", "compact", "work"]
SEED, TRIALS = 7107, 3
MASK = suite.MASK
FLAGS = MASK << 3


def service(path, mode, trace=False):
    s = Service(path, slots=8, warm=True, executable=WORKER,
                mode="serial" if mode == "serial" else "live")
    s.settings["GPU_STAGE_GRID"] = "streams" if mode == "serial" else mode
    if trace:
        s.settings["GPU_STAGE_TRACE"] = "1"
    return s


def independent(target, wrapper):
    return dict(graph.env(target, "disabled"), RUSTC_GPU_WHOLE=",".join(graphs.CRATES),
                RUSTC_WRAPPER=str(wrapper), RUSTC_GPU_INSTANCES="1",
                RUSTC_GPU_BACKEND=str(CLIENT), GPU_SSA_MASK=str(MASK))


def prepare(root):
    """Single-request references from the same GPU7 compiler and fresh native links."""
    graphs.CRATES = [f"probe{i}" for i in range(8)]
    graphs.MODELS = 512
    work = root / "models"
    expected = graphs.extra(work, "models")
    wrapper = root / "wide"
    wrapper.write_text("""#!/bin/sh
if [ "$2" = "--crate-name" ] && [ "$3" != driver ]; then
    export RUSTC_GPU_WIDE="$3"
    if [ -n "$CAPTURE_DIR" ]; then export RUSTC_GPU_BACKEND="$CAPTURE_DIR/$3/record"; fi
fi
exec "$@"
""")
    wrapper.chmod(0o755)
    direct = root / "direct"
    direct.mkdir()
    for name in graphs.CRATES:
        (direct / name).mkdir()
        check.capture(direct / name)
    target = direct / "target"
    env = dict(independent(target, wrapper), CAPTURE_DIR=str(direct))
    baseline.invoke(corpus.build_command("driver", "release"), work, env, direct / "cargo")
    objects, _ = graphs.outputs(direct, target, True, graphs.CRATES, expected)
    chain, _ = graph.workspace(root / "chain")
    owner = r.capture_edit(direct / "chain", chain, "generic", MASK)
    corpus.check_output(direct / "chain/target/release/generic", *corpus.cases()["generic"])
    captures, refs = {}, {}
    for name in graphs.CRATES + list(r.generic.NATIVE):
        path = (direct if name in graphs.CRATES else direct / "chain") / name
        request, reply = captures[name] = [(path / part).read_bytes() for part in ("request", "reply")]
        require(request[:4] == b"GPU7" and reply[:4] == b"\x7fELF", name)
        refs[name] = dict(request=graph.fingerprint(request), object=graph.fingerprint(reply[:-16]),
                          sha=sha(reply[:-16]))
        require(objects.get(name, refs[name]["sha"]) == refs[name]["sha"], name)
    save(root / "references.json", refs)
    return dict(driver=work, generic=chain), expected, owner, refs, captures


def overlap(path, rows):
    """Sweep lowering block intervals on the global device timer, combining same-unit blocks."""
    events = []
    for row in rows:
        nonce = row["nonce"]
        data = (path / f"trace-{nonce}").read_bytes()
        require(data, "empty lowering trace")
        for start, end in struct.iter_unpack("<QQ", data):
            require(end > start, "invalid lowering interval")
            events.extend([(start, 1, nonce), (end, -1, nonce)])
    active, times = Counter(), Counter()
    previous = 0
    for at, delta, nonce in sorted(events):
        if active and at > previous:
            times[len(active)] += at - previous
        active[nonce] += delta
        if not active[nonce]:
            del active[nonce]
        previous = at
    return dict(peak=max(times), union_ns=sum(times.values()),
                overlap_ns=sum(v for k, v in times.items() if k >= 2), widths_ns=times)


def measure(folder, package, mode, s, work, expected, owner, refs, trace):
    folder.mkdir()
    target = folder / "target"
    batch = package == "driver"
    env = independent(target, folder.parent / "wide") if batch else r.environment(package, target, "gpu", MASK)
    env.update(s.env)
    before = len(s.rows())
    trial = baseline.invoke(corpus.build_command(package, "release"), work, env, folder / "cargo")
    stderr = (folder / "cargo.stderr").read_text()
    if batch:
        objects, receipts = graphs.outputs(folder, target, True, graphs.CRATES, expected)
    else:
        binary = target / "release/generic"
        corpus.check_output(binary, *corpus.cases()["generic"])
        owner.linked(binary)
        receipts = list(graph.receipts(stderr, r.generic.NATIVE).values())
        units = r.generic.verify_units([u for u in map(json.loads, (folder / "cargo.jsonl").read_text().splitlines())
                                        if u["reason"] == "compiler-artifact"])
        archive, = [Path(p) for p in units["itertools"]["filenames"] if p.endswith(".rlib")]
        objects = {"itertools": sha(graph.member(archive))}
    for name, value in objects.items():
        require(refs[name]["sha"] == value, f"wrong archive {name}")
    rows = s.completed(before + len(receipts))[before:]
    resident.verify(rows, stderr, receipts, expected_flags=FLAGS)
    for rec in receipts:
        name = rec["crate"]
        require(all(rec[k] == refs[name][k] for k in ("request", "object")), f"substitution {name}")
        row, = [row for row in rows if row["request"] == rec["request"]]
        row.update(crate=name)
    result = dict(trial, package=package, mode=mode, **probes.metrics(s, rows))
    if trace:
        result["lower"] = overlap(s.path, rows)
        require(mode != "serial" or not result["lower"]["overlap_ns"], "serial overlapped")
    save(folder / "result.json", result)
    print(folder.name, round(trial["wall_ns"] / 1e6, 2), result["sizes"],
          result.get("lower", {}).get("peak"), flush=True)
    return result


def main():
    os.sched_setaffinity(0, flat.CPUS)
    require(not any(k.startswith(("GPU_", "RUSTC_GPU_")) or k == "CAPTURE_DIR" for k in os.environ),
            "ambient settings")
    root = check.begin("stage-service-")
    try:
        workers = flat.identity()
        save(root / "policy.json", dict(seed=SEED, trials=TRIALS, jobs=corpus.JOBS, mask=MASK,
              workers=workers, affinity=sorted(os.sched_getaffinity(0)), service=sha(WORKER.read_bytes())))
        works, expected, owner, refs, captures = prepare(root)
        rng = random.Random(SEED)
        with ExitStack() as stack, (root / "cargo.jsonl").open("x", buffering=1) as log:
            services = {m: stack.enter_context(service(root / m, m)) for m in MODES}
            for package, work in works.items():
                for label in ["warmup", *range(TRIALS), "trace"]:
                    trace = label == "trace"
                    for mode in rng.sample(MODES, len(MODES)):
                        context = (service(root / f"trace-{package}-{mode}", mode, True)
                                   if trace else nullcontext(services[mode]))
                        with context as s:
                            row = measure(root / f"{package}-{label}-{mode}", package, mode,
                                          s, work, expected, owner, refs, trace)
                        print(json.dumps(dict(row, label=label)), file=log)
            probes.exercise(root, services, captures, rng)
        require(flat.identity() == workers, "worker changed during test")
        print(root / "cargo.jsonl", flush=True)
    except (Exception, SystemExit):
        (root / "failure.log").write_text(traceback.format_exc())
        raise


if __name__ == "__main__":
    main()
