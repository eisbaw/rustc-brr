"""Measure two matched GPU7 schedules on frozen generic and a separate loop probe."""

from contextlib import ExitStack
from pathlib import Path
from statistics import median
import json
import os
import random
import re
import subprocess
import sys
import time
import traceback

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "source-confirmation"))
import suite
import release as r
from release import require, save, flat, graph, corpus, check, generic, baseline

SEED = 7071
SIZES = (100, 225)
WORKERS = {**flat.WORKERS, **{"new-" + k: v.with_name("quality-" + k)
                              for k, v in flat.WORKERS.items()}}
CLIENT = r.CLIENT.with_name("quality-client")
MODES = ["stock", "disabled", "llvm", *WORKERS]
FRONTEND = dict(RUSTC_GPU_FRONTEND="8", RUSTC_GPU_RANK="1")


def identity():
    workers = flat.identity()
    version = r.sha(f"GPU7_NATIVE_QUALITY=1:{workers['native']}".encode())
    revised = {}
    for path in (CLIENT, WORKERS["new-gpu"], WORKERS["new-cpu"]):
        require(flat.control.output(path, "--version") == version, f"stale {path}")
        revised[path.name] = r.sha(path.read_bytes())
    require(not re.search(r"cuda|nvidia|not found", flat.control.output("ldd", WORKERS["new-cpu"]),
                          re.I), "unexpected CUDA dependency in CPU worker")
    return dict(control=workers, version=version, revised=revised)


def capture(root):
    """Compile the real requests independently. Keep both versions of every ELF."""
    work, _ = graph.workspace(root)
    folder = root / "record"
    backend = r.args.recorder(folder, *generic.NATIVE)
    env = generic.environment(folder / "target", backend, suite.MASK)
    env.update(FRONTEND)
    env["RUSTFLAGS"] = f"-Zdump-mir=runtime-optimized -Zdump-mir-dir={folder}/mir"
    baseline.invoke(corpus.build_command("generic", "release"), work, env, folder / "cargo")
    corpus.check_output(folder / "target/release/generic", generic.ARGS, generic.VALUE)
    owners = {False: {}, True: {}}
    for crate in generic.NATIVE:
        path = folder / crate
        data = (path / "request").read_bytes()
        require(data.startswith(b"GPU7"), crate)
        for revised, prefix in ((False, ""), (True, "new-")):
            replies = []
            for schedule in ("cpu", "gpu"):
                label = prefix + schedule
                p = subprocess.run([WORKERS[label]], env=env, input=data, capture_output=True,
                                   timeout=60)
                (path / (label + ".log")).write_bytes(p.stderr)
                p.check_returncode()
                replies.append(p.stdout)
            require(replies[0] == replies[1], f"{crate} {prefix}CPU/GPU reply differs")
            if not revised:
                require(replies[0] == (path / "reply").read_bytes(), "different original reply")
            obj = path / (prefix + "generic-worker.o")
            obj.write_bytes(replies[0][:-16])
            anchor = "main" if crate == "generic" else next(
                name for name in graph.text_symbols(obj) if "16checked_binomial" in name)
            owner = owners[revised][crate] = generic.Ownership(obj, anchor)
            owner.request = graph.fingerprint(data)
            require(replies[0][-16:] == b"".join(int(x, 16).to_bytes(8, "little")
                    for x in (owner.request, owner.obj)), "wrong direct reply receipt")
    return owners


def overflow_source(work):
    """Reach a reference multiply overflow in one triple, without a cubic run."""
    path = work / "generic/src/main.rs"
    source = path.read_text()
    require(source.count("(1..=n)") == source.count("u64::from(bench_input::BIAS)") == 1,
            "changed arithmetic probe")
    path.write_text(source.replace("(1..=n)", "(65534..=n)").replace(
        "u64::from(bench_input::BIAS)",
        "u64::from(bench_input::BIAS / (n - 65535)) + "
        "u64::from((n + 1).checked_mul(n + 1).unwrap_or(0))"))


def arithmetic(root, services):
    """Mandatory checks and explicitly requested checked arithmetic must survive."""
    group = {}
    for label in MODES:
        path = root / ("arithmetic-" + label)
        row, binary = build(path, label, services.get(label), probe=overflow_source)
        # 65534 has no triples and the divisor wraps to u32::MAX.
        # 65536 has one non-Pythagorean triple, with an overflowing square.
        # A dropped checked_mul flag would give 131073 instead of zero at 65536.
        corpus.check_output(binary, ["65534"], 65535**2)
        corpus.check_output(binary, ["65536"], 1)
        panic = subprocess.run([binary, "65535"], capture_output=True, timeout=10)
        (path / "panic.stderr").write_bytes(panic.stderr)
        require(panic.returncode == 101 and not panic.stdout and
                b"attempt to divide by zero" in panic.stderr, f"missing required panic {label}")
        group[label] = row
    compare(group)
    save(root / "arithmetic.json", group)

    # GPU7 only admits sessions with optional overflow checks disabled.
    path = root / "unsupported"
    work, target = graph.workspace(path)
    env = generic.environment(target, WORKERS["new-gpu"], suite.MASK)
    env["RUSTFLAGS"] = "-Coverflow-checks=yes"
    p = subprocess.run(corpus.build_command("generic", "release"), env=env, cwd=work,
                       capture_output=True, timeout=60)
    (path / "cargo.stderr").write_bytes(p.stderr)
    (path / "cargo.jsonl").write_bytes(p.stdout)
    require(p.returncode and b"no overflow checks" in p.stderr + p.stdout and
            not (target / "release/generic").exists(), "unexpected checked-session behavior")


def loop_source(work):
    """Repeat the frozen expression with runtime inputs, including parsing in the clock."""
    path = work / "generic/src/main.rs"
    source = path.read_text()
    begin = "    let n: u32 = std::env::args().nth(1).unwrap().parse().unwrap();"
    end = '    println!("{}", value + u64::from(bench_input::BIAS));'
    require(source.count(begin) == source.count(end) == 1, "changed generic source")
    path.write_text(source.replace(begin, """    let mut total = 0u64;
    let start = std::time::Instant::now();
    for arg in std::env::args().skip(1) {
        let n: u32 = arg.parse().unwrap();""").replace(end, """        total += value + u64::from(bench_input::BIAS);
    }
    let elapsed = start.elapsed();
    println!("{} {} {}", total, elapsed.as_secs(), elapsed.subsec_nanos());"""))


def build(path, label, service, owners=None, *, probe=None):
    work, target = graph.workspace(path)
    mode = label.removeprefix("new-")
    env = r.environment("generic", target, mode, suite.MASK)
    if probe:
        probe(work)
    if mode != "stock":
        env.update(FRONTEND)
    if service:
        service.check_identity()
        if mode == "cpu":
            maps = Path(f"/proc/{service.pid}/maps").read_text()
            require(not re.search(r"libcuda|libnvidia|/dev/nvidia", maps), "GPU in CPU worker")
        offset = len(service.rows())
        previous = len((service.path / "stderr").read_text())
        env.update(service.env)
        if label.startswith("new-"):
            env["RUSTC_GPU_BACKEND"] = str(CLIENT)
    start = time.monotonic_ns() // 1000
    row = baseline.invoke(corpus.build_command("generic", "release"), work, env, path / "cargo")
    row.update(start_us=start, end_us=time.monotonic_ns() // 1000, events=[], label=label)
    if service:
        row["events"] = service.completed(offset + 2)[offset:]
        row["counts"] = flat.counters((service.path / "stderr").read_text()[previous:],
                                      mode, row["events"])
        require(len(row["counts"]) == 2, "missing allocation counters")
        row["worker_us"] = sum(e["complete"] - e["begin"] for e in row["events"])
    binary = target / "release/generic"
    if probe:
        stderr = (path / "cargo.stderr").read_text()
        if service:
            generic.physical(row, stderr, row["events"], suite.MASK)
        else:
            require("GPU " not in stderr, "unexpected probe dispatch")
        row["binary"] = r.sha(binary.read_bytes())
    else:
        r.verify(row, path, work, target, "generic", mode, generic.NATIVE, suite.MASK,
                 owners[label.startswith("new-")] if service else {})
        row.update(r.confirmation.native(binary, generic.ARGS, generic.VALUE))
        for n in (0, 5, 25, 225):
            expected = generic.perimeter(n)
            start = time.monotonic_ns()
            corpus.check_output(binary, [str(n)], expected)
            row[f"process_{n}_ns"] = time.monotonic_ns() - start
    return row, binary


def loop(binary, inputs):
    p = subprocess.run([binary, *map(str, inputs)], capture_output=True, check=True, timeout=30)
    total, seconds, nanos = map(int, p.stdout.split())
    require(not p.stderr and total == sum(map(generic.perimeter, inputs)),
            f"wrong repeated result {binary} {inputs}: {p.stdout!r} {p.stderr!r}")
    require(0 <= nanos < 10**9 and seconds >= 0, "invalid loop timer")
    return (seconds * 10**9 + nanos) / len(inputs)


def compare(group):
    for prefix in ("", "new-"):
        a, b = [group[prefix + m] for m in ("cpu", "gpu")]
        require(a["counts"] == b["counts"] and a["binary"] == b["binary"],
                f"different {prefix}CPU/GPU counters or linked bytes")
    requests = {tuple(e["request"] for e in group[m]["events"]) for m in WORKERS}
    require(len(requests) == 1, "different indexed inputs")


def experiment(root, services, rng, owners):
    binaries, probes = {}, {}
    for label in MODES:
        probes[label], binaries[label] = build(root / ("probe-" + label), label, services.get(label),
                                              probe=loop_source)
    save(root / "probes.json", probes)
    for binary in binaries.values():
        loop(binary, [0, 5, 25, 100])
    compare(probes)
    groups = []
    with (root / "rows.jsonl").open("x", buffering=1) as log:
        for i, order in enumerate(r.confirmation.orders(rng, MODES)):
            group = {}
            for label in order:
                path = root / f"{i}-{label}"
                row, binary = build(path, label, services.get(label), owners)
                if i == 0:
                    inspect(root, binary, label)
                for n in SIZES:
                    row[f"loop_{n}_ns"] = loop(binaries[label], [n] * (10 if n == 100 else 3))
                row["round"] = i
                print(json.dumps(row), file=log)
                group[label] = row
            compare(group)
            require(all(row["units"] == group["stock"]["units"] for row in group.values()),
                    "different Cargo dependency graph")
            print(i, {k: round(v["wall_ns"] / 1e6, 1) for k, v in group.items()}, flush=True)
            groups.append(group)
    return groups[1:]


def inspect(root, binary, label):
    corpus.check_output(binary, ["25"], generic.perimeter(25))
    if label == "new-gpu":
        try:
            corpus.check_output(binary, ["25"], generic.perimeter(25) + 1)
        except SystemExit as exc:
            (root / "rejected.txt").write_text(str(exc))
        else:
            raise RuntimeError("accepted wrong result")
    dis = subprocess.check_output(["/usr/bin/objdump", "-dC", binary], text=True)
    (root / (label + ".asm")).write_text(dis)


def summary(groups, rng):
    def ratio(a, b, field):
        return r.stats.paired([g[a][field] / g[b][field] for g in groups], rng)

    fields = ("wall_ns", "runtime_ns", "process_0_ns", "process_225_ns", "loop_100_ns",
              "loop_225_ns", "binary_bytes", "text_bytes")
    modes = {m: {k: median(g[m][k] for g in groups) for k in fields} for m in MODES}
    for m in WORKERS:
        modes[m]["worker_us"] = median(g[m]["worker_us"] for g in groups)
    quality = ratio("new-gpu", "stock", "runtime_ns")
    change = {k: ratio("new-gpu", "gpu", k) for k in fields[:6]}
    # F-b084f271 compares absolute medians. Keep paired ratios separate.
    criterion = all(modes["new-gpu"][k] <= modes["gpu"][k]
                    for k in ("loop_100_ns", "loop_225_ns"))
    criterion &= modes["new-gpu"]["wall_ns"] <= 1.05 * modes["gpu"]["wall_ns"]
    return dict(modes=modes, change=change, quality=quality, quality_pass=quality["ci95"][1] <= 1.05,
                schedule_pass=criterion)


def main():
    os.sched_setaffinity(0, flat.CPUS)
    require(os.sched_getaffinity(0) == flat.CPUS, "affinity")
    require(not any(k.startswith(("GPU_", "RUSTC_GPU_")) for k in os.environ), "ambient GPU overrides")
    root = check.begin("native-quality-")
    try:
        workers = identity()
        baseline.check_cargo_config(root)
        save(root / "policy.json", dict(seed=SEED, jobs=corpus.JOBS, mask=suite.MASK, workers=workers,
                                       affinity=sorted(flat.CPUS), frontend=FRONTEND,
                                       snapshot=baseline.snapshot()))
        owners = capture(root / "direct")
        with ExitStack() as stack:
            services = {}
            for label, executable in WORKERS.items():
                worker = r.Service(root / ("daemon-" + label), warm=True, executable=executable)
                if label.startswith("new-"):
                    worker.version = workers["version"]
                services[label] = stack.enter_context(worker)
            arithmetic(root, services)
            groups = experiment(root, services, random.Random(SEED), owners)
        require(workers == identity(), "worker changed during measurement")
        result = summary(groups, random.Random(SEED))
        save(root / "results.json", result)
        print(result, flush=True)
    except (Exception, SystemExit):
        (root / "failure.log").write_text(traceback.format_exc())
        raise


if __name__ == "__main__":
    main()
