"""TASK-091. Whole native dependencies under pristine Cargo consumers."""
from contextlib import ExitStack, nullcontext
import importlib.util
import json
from pathlib import Path
import random
import re
from statistics import median
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "whole-batch"))
import resident
import tracing
from resident import CLIENT, Service, graph, check, control, require, sha
from graph import baseline, corpus, SELECTED, PACKAGE
import check_cargo

spec = importlib.util.spec_from_file_location("journey", HERE.parent / "analysis-journey/run.py")
journey = importlib.util.module_from_spec(spec)
spec.loader.exec_module(journey)

CPU = check.WORKER.with_name("source-flat")
COMMAND = corpus.build_command(PACKAGE, "release")
XID, LEXER = SELECTED
WARM = ("live", "serial", "cpu")
MODES = ("stock", "disabled", "llvm", "direct", "cold", *WARM)


def save(path, data):
    path.write_text(json.dumps(data, default=str, indent=2) + "\n")


def identity():
    workers = resident.identity()
    require(control.output(CPU, "--version") == workers["native"], "stale CPU control")
    workers.update(cpu=sha(CPU.read_bytes()), wrapper=sha((HERE / "wrapper.sh").read_bytes()))
    require(workers["cpu"] != workers["service"], "CPU and GPU workers alias")
    return workers


def environment(target, mode, server=None, backend=None):
    if mode in ("stock", "disabled"):
        return graph.env(target, mode)
    backend = backend or (CLIENT if server else check.WORKER)
    env = graph.env(target, "llvm" if mode == "llvm" else "gpu", backend)
    # Share the exact env-dep variables with Cargo, including both names.
    env.update(RUSTC=str(control.RUSTC), RUSTC_WRAPPER=str(HERE / "wrapper.sh"),
               PAIRED_RUSTC=str(check.RUSTC), PAIRED_SYSROOT=str(control.SYSROOT),
               RUSTC_GPU_SOURCE_ABI=control.PIN[:9])
    if server:
        env.update(server.env)
    return env


def width(rows, start, end):
    events = []
    for r in rows:
        events.extend([(r[start], 1), (r[end], -1)])
    active = peak = 0
    for _, step in sorted(events):
        active += step
        peak = max(peak, active)
    return peak


def dispatch(row, stderr, physical, dirty, cached):
    """Match all printed receipts, distinguishing the cached ones by physical nonce."""
    receipts = graph.receipts(stderr)
    printed = [int(n) for n in re.findall(r"^GPU resident nonce=(\d+) bytes=", stderr, re.M)]
    wanted = [n for n in SELECTED if n in dirty]
    require(len(wanted) == len(physical), "missing physical submission")
    observed = dict(zip(wanted, physical, strict=True))
    for name, request in observed.items():
        require(row["start_us"] <= request["sent"] <= request["received"] <= request["begin"]
                <= request["complete"] <= row["end_us"], "stale request")
        require(bytes.fromhex(request["magic"])[::-1] == (b"GPU6" if name == XID else b"GPU7"),
                "unexpected request policy")
    current = {**cached, **observed}
    bound = [current[n] for n in SELECTED]
    resident.verify(bound, stderr, list(receipts.values()))
    require(printed == [r["nonce"] for r in bound], "incorrect cached receipt order")
    for name, request in current.items():
        require(all(request[k] == receipts[name][k] for k in ("request", "object")),
                f"wrong archive delivery {name}")
    row.update(physical=observed, inflight=width(physical, "sent", "complete"),
               compiling=width(physical, "begin", "complete"))
    return current


def quality(binary, *, bias=0):
    # Amplify scanner work. Check the original frozen case separately in graph.inspect.
    args, expected = corpus.cases()[PACKAGE]
    text = (args[0] + " ") * 2048
    times = []
    for _ in range(6):
        start = time.monotonic_ns()
        # A leaf edit adds its bias once to the complete sum.
        corpus.check_output(binary, [text], 1 + (expected - 1) * 2048 + bias)
        times.append(time.monotonic_ns() - start)
    return dict(binary_bytes=binary.stat().st_size, text_bytes=int(control.output("size", binary)
                .splitlines()[1].split()[0]), runtime_ns=times, runtime_median_ns=median(times[1:]))


def verify_service(server, workers, cpu=False):
    server.check_identity()
    require(server.executable == (CPU if cpu else check.WORKER)
            and server.digest == workers["cpu" if cpu else "service"]
            and sha(CLIENT.read_bytes()) == workers["client"], "worker identity changed")
    if cpu:
        mapped = Path(f"/proc/{server.pid}/maps").read_text()
        require(not re.search(r"libcuda|libnvidia|/dev/nvidia", mapped, re.I), "GPU in CPU worker")


def trial(folder, work, mode, reference, workers, persistent=None, trace=False):
    folder.mkdir()
    target, log = folder / "target", folder / "cargo"
    if persistent:
        verify_service(persistent, workers, mode == "cpu")
    begin = len(persistent.rows()) if persistent else 0
    scope = Service(folder / "service", trace=trace) if mode == "cold" else nullcontext(persistent)
    with scope as server:
        env = environment(target, mode, server)
        start = time.monotonic_ns() // 1000
        row = baseline.invoke(COMMAND, work, env, log)
        end = time.monotonic_ns() // 1000
    row.update(start_us=start, end_us=end, total_ns=row["wall_ns"])
    kind = mode if mode in ("stock", "disabled", "llvm") else "gpu"
    row.update(graph.inspect(log, target, kind, reference=reference if kind == "gpu" else None))
    if server:
        physical = server.completed(begin + 2)[begin:]
        dispatch(row, log.with_suffix(".stderr").read_text(), physical, graph.UNITS, {})
        if not persistent:
            require(server.digest == workers["service"], "wrong cold GPU worker")
            row.update(service=server.stats, total_ns=server.stats["elapsed_ns"])
        if trace:
            row["trace"] = tracing.inspect(server, row["wall_ns"])
    row.update(quality(target / "release" / PACKAGE))
    save(folder / "trial.json", row)
    return row


def screen(root, work, reference, workers):
    rng = random.Random(9107)
    rows = []
    with ExitStack() as stack:
        services = {m: stack.enter_context(Service(root / m, warm=True,
                    executable=CPU if m == "cpu" else check.WORKER,
                    mode="serial" if m == "serial" else "live")) for m in WARM}
        for i in range(4):
            for mode in rng.sample(MODES, len(MODES)):
                row = trial(root / f"{i}-{mode}", work, mode, reference, workers, services.get(mode))
                rows.append(dict(mode=mode, round=i, warmup=i == 0, **row))
                print(i, mode, row["total_ns"] / 1e6, flush=True)
    medians = {}
    for mode in MODES:
        samples = [r for r in rows if r["mode"] == mode and not r["warmup"]]
        medians[mode] = {key: median(r[key] for r in samples)
                         for key in ("total_ns", "runtime_median_ns", "text_bytes", "binary_bytes")}
        if mode in services:
            require(len(services[mode].rows()) == 8, f"extra dispatches {mode}")
    # Identical requests and object members are checked against the capture on every build.
    for i in range(4):
        binaries = {r["binary"] for r in rows if r["round"] == i and r["mode"] in (*WARM, "cold", "direct")}
        require(len(binaries) == 1, f"control executable mismatch round {i}")
    return dict(rows=rows, medians=medians, services={m: s.stats for m, s in services.items()})


def capture_and_reject(root, work):
    direct = root / "capture"
    direct.mkdir()
    target = direct / "target"
    env = environment(target, "direct", backend=check_cargo.capture(direct))
    baseline.invoke(COMMAND, work, env, direct / "cargo")
    result = graph.inspect(direct / "cargo", target, "gpu", reference=direct, probes=direct)
    for name in SELECTED:
        data = (direct / name / "request").read_bytes()
        reply = subprocess.check_output([CPU], input=data, env=check.env_for(direct), timeout=30)
        require(reply == (direct / name / "reply").read_bytes(), f"CPU reply differs {name}")
    stale = root / "stale"
    stale.mkdir()
    env = environment(stale / "target", "direct", backend=check_cargo.capture(stale, stale=True))
    proc = subprocess.run(COMMAND, cwd=work, env=env, capture_output=True, timeout=90)
    (stale / "failure.log").write_bytes(proc.stdout + proc.stderr)
    require(proc.returncode == 101 and b"wrong whole crate response" in proc.stdout + proc.stderr
            and not list((stale / "target").rglob("librustc_lexer*.rlib"))
            and not (stale / "target/release/compiler").exists(), "accepted stale reply")
    require((stale / XID / "reply").read_bytes() == (stale / LEXER / "reply").read_bytes()
            and (stale / XID / "request").read_bytes() != (stale / LEXER / "request").read_bytes(),
            "stale injection missed")
    partial = root / "partial"
    partial.mkdir()
    env = environment(partial / "target", "direct")
    env.pop("RUSTC_GPU_WIDE")
    env["RUSTC_GPU_WHOLE"] = XID
    baseline.invoke(COMMAND, work, env, partial / "cargo")
    graph.outputs(partial / "target/release/compiler")
    log = (partial / "cargo.stderr").read_text()
    graph.receipts(log, (XID,))
    try:
        graph.inspect(partial / "cargo", partial / "target", "gpu")
    except RuntimeError as err:
        require("wrong dispatches" in str(err), err)
    else:
        raise RuntimeError("missed partial build")
    result.update(stale_exit=proc.returncode, missing_detected=True)
    return direct, result


def break_api(lexer):
    old = "pub fn tokenize(mut input: &str)"
    source = lexer.read_text()
    require(source.count(old) == 1, "tokenize API drift")
    # Also add a concrete function so a successful edit must replace the GPU7 object.
    lexer.write_text(source.replace(old, "pub fn tokenize(mut input: &str, _offset: u32)")
                     + "\npub fn edit_delta() -> u64 { 13 }\n")


def repair(caller):
    text = caller.read_text()
    require(text.count("tokenize(&input)") == text.count("value + u64::") == 1, "consumer drift")
    caller.write_text(text.replace("tokenize(&input)", "tokenize(&input, 0)")
                      .replace("value + u64::", "value + rustc_lexer::edit_delta() + u64::"))


def broken(folder, work, env, target):
    proc = subprocess.run(COMMAND, cwd=work, env=env, capture_output=True, timeout=90)
    (folder / "cargo.stderr").write_bytes(proc.stderr)
    (folder / "cargo.jsonl").write_bytes(proc.stdout)
    require(proc.returncode == 101 and b"E0061" in proc.stdout + proc.stderr
            and b"tokenize" in proc.stdout + proc.stderr, "expected tokenize signature failure")
    units = {u["target"]["name"]: u for u in map(json.loads, proc.stdout.splitlines())
             if u["reason"] == "compiler-artifact"}
    require(set(units) == graph.UNITS - {PACKAGE}
            and {n for n, u in units.items() if not u["fresh"]} == {LEXER}, "wrong API rebuild")
    archive, = [Path(p) for p in units[LEXER]["filenames"] if p.endswith(".rlib")]
    obj = graph.member(archive)
    receipts = graph.receipts(proc.stderr.decode())
    require(graph.fingerprint(obj) == receipts[LEXER]["object"], "failed build archive")
    previous = target / "release" / PACKAGE
    return dict(exit=101, error="E0061", rebuilt=[LEXER], object=sha(obj),
                old_binary=sha(previous.read_bytes()) if previous.is_file() else None)


def edits(folder, workers, api=False):
    if api:
        folder.mkdir()
        lexer, caller = journey.prepare(folder)
        work, target = folder / "workspace", folder / "target"
    else:
        work, target = graph.workspace(folder)
    result, cached = {}, {}
    delta = 0
    with Service(folder / "service", warm=True) as server:
        for step in (("prime", "break", "repair", "noop") if api else ("prime", "bias", "noop")):
            dirty = {"prime": graph.UNITS, "break": {LEXER}, "repair": {PACKAGE},
                     "bias": {PACKAGE, "bench_input"}, "noop": set()}[step]
            if step == "break":
                break_api(lexer)
            if step == "repair":
                repair(caller)
                delta = 13
            if step == "bias":
                delta = corpus.edit(work, PACKAGE, "public")
            record = folder / step
            record.mkdir()
            env = environment(target, "live", server)
            verify_service(server, workers)
            before = len(server.rows())
            start = time.monotonic_ns() // 1000
            if step == "break":
                row = broken(record, work, env, target)
            else:
                row = baseline.invoke(COMMAND, work, env, record / "cargo")
            row.update(start_us=start, end_us=time.monotonic_ns() // 1000)
            rows = server.completed(before + len(dirty.intersection(SELECTED)))[before:]
            stderr = (record / "cargo.stderr").read_text()
            cached = dispatch(row, stderr, rows, dirty, cached)
            if step != "break":
                row.update(graph.inspect(record / "cargo", target, "gpu", rebuilt=dirty, delta=delta))
                row["object"] = row["libraries"][LEXER]["object"]
            result[step] = row
            save(record / "result.json", row)
    require(len(server.rows()) == 2 + int(api), "unaccounted requests during edits")
    prime, changed, noop = result["prime"], result["repair" if api else "bias"], result["noop"]
    require(prime["binary"] != changed["binary"] == noop["binary"], "incorrect edited binary")
    if api:
        require(prime["object"] != result["break"]["object"] == changed["object"] == noop["object"]
                and result["break"]["old_binary"] in (None, prime["binary"]), "stale API artifacts")
        symbol, = [s for s in graph.text_symbols(target / "release/compiler")
                   if LEXER in s and "edit_delta" in s]
        result["trap"] = graph.require_trap(target / "release/compiler", folder / "trap-edited",
                                            symbol, corpus.cases()[PACKAGE][0])
    else:
        require(prime["object"] == changed["object"] == noop["object"], "BIAS changed lexer object")
    result["service"] = server.stats
    return result


def main():
    root = check.begin("stock-graph-")
    workers = identity()
    results = dict(workers=workers, snapshot=baseline.snapshot(), jobs=corpus.JOBS,
                   cargo_home=str(baseline.check_cargo_config(root)))
    work, _ = graph.workspace(root / "frozen")
    reference, results["capture"] = capture_and_reject(root, work)
    results["bias"] = edits(root / "bias", workers)
    results["api"] = edits(root / "api", workers, api=True)
    results["diagnostic"] = trial(root / "trace", work, "cold", reference, workers, trace=True)
    results["screen"] = screen(root, work, reference, workers)
    require(identity() == workers, "changed worker during screen")
    save(root / "results.json", results)
    print(results["screen"]["medians"], flush=True)


if __name__ == "__main__":
    main()
