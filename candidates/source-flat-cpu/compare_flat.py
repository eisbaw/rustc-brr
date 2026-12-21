"""TASK-054. Match compiler inputs, pass policy and outputs before comparing Cargo time."""

from contextlib import ExitStack
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import traceback

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / x) for x in ("source-cargo", "device-ssa", "source-types")]
import source_graph as sg
import measure_source
import journey
import measure_ssa as ssa
import check_types
import confirmation
import sampling
from source_graph import (
    Service,
    graphs,
    graph,
    check,
    control,
    baseline,
    resident,
    sha,
    require,
    FROZEN,
    GENERATED,
)

FLAT = check.WORKER.with_name("source-flat")
WORKERS = {"cpu": FLAT, "gpu": check.WORKER}
MODES = ["stock", "llvm", *WORKERS]
CPUS = {5, 6, 7, 8, 15, 16, 17, 18}


def identity():
    result = resident.identity()
    require(control.output(FLAT, "--version") == result["native"], "stale CPU compiler")
    deps = control.output("ldd", FLAT)
    require(not re.search(r"cuda|nvidia|not found", deps, re.I), deps)
    result.update(flat=sha(FLAT.read_bytes()), dependencies=re.sub(r"0x[0-9a-f]+", "", deps))
    require(result["service"] != result["flat"], "same executable for both schedules")
    return result


def verify_service(service, mode):
    service.check_identity()
    require(service.executable == WORKERS[mode], "wrong compiler schedule")
    if mode == "cpu":
        mapped = Path(f"/proc/{service.pid}/maps").read_text()
        require(not re.search(r"libcuda|libnvidia|/dev/nvidia", mapped, re.I), "GPU in CPU worker")


def counters(log, mode, requests=None):
    rows = []
    for row in resident.counter_rows(log, mode, requests):
        row.pop("extra_bytes", None)  # allocation strategy, not a transformation
        rows.append(tuple(sorted(row.items())))
    return sorted(rows)


def run_worker(folder, data, mode, mask):
    env = check.env_for(folder)
    if mask is not None:
        env.update(GPU_SSA_MASK=str(mask))
    log = folder / f"{mode}-{mask}"
    cmd = [WORKERS[mode]]
    if mode == "cpu" and mask == 31:
        cmd = ["strace", "-f", "-e", "trace=execve,openat", "-o", str(log) + ".trace", *cmd]
    p = subprocess.run(cmd, input=data, capture_output=True, timeout=60, env=env)
    log.write_bytes(p.stderr)
    log.with_suffix(".bin").write_bytes(p.stdout)
    require(p.returncode == 0, (log, p.stderr[-1000:]))
    if cmd[0] == "strace":
        trace = Path(str(log) + ".trace").read_text()
        require(
            trace.count("execve(") == 1
            and not re.search(r"libcuda|libnvidia|/dev/nvidia", trace, re.I),
            "CPU worker launched another program or accessed CUDA",
        )
    return p.stdout, counters(p.stderr.decode(), mode)


def equal(a, b):
    require(a[0] == b[0], "different native replies")
    require(a[1] == b[1], "different transformation counts")


def direct(root):
    """Use real optimized-MIR captures, typed source bundles, closure and ADT inputs."""
    root.mkdir()
    inputs = {
        "state": ssa.memory.HERE / "state.rs",
        "adler2": ssa.memory.adler_source(),
        "unicode_xid": check.unicode_source("unicode-xid", "0.2.6"),
        "rustc_lexer": check.unicode_source("rustc_lexer", "0.1.0"),
    }
    out = {}
    deps = {}
    _, cases = ssa.lexer.cases()
    raw = {}
    for name, src in inputs.items():
        (root / name).mkdir()
        lib, _ = ssa.record(root, name, "on", src, deps)
        deps[name] = lib
        ssa.checks(name, lib, deps, cases, None)
        raw[name] = (lib.parent / "request").read_bytes()
    for name, src in [
        ("choose", check_types.INSTANCES / "choose.rs"),
        ("records", check_types.HERE / "records.rs"),
    ]:
        lib, _ = check_types.library.build(root, name, src, types=True, record=True)
        raw[name] = (lib.parent / "request").read_bytes()
    expected = graphs.extra(root / "models", "hir")
    require(len(expected) == 8192 * 8, "wrong generated tests")
    raw["models"] = sg.source_bytes("model00", root / "models/model00/lib.rs", b"a" * 32)
    bad = root / "bad.rs"
    bad.write_text("pub fn f(x:u64) -> bool { x }\n")
    raw["reject"] = sg.source_bytes("reject", bad, b"b" * 32)
    for name, data in raw.items():
        area = root / (name + "-parity")
        area.mkdir()
        (area / "request").write_bytes(data)
        rows = {}
        for mask in (None, 0, 31):
            gpu = run_worker(area, data, "gpu", mask)
            cpu = run_worker(area, data, "cpu", mask)
            equal(gpu, cpu)
            obj = gpu[0][:-16]
            require(obj.startswith(b"HIR!" if name == "reject" else b"\x7fELF"), name)
            require(len(cpu[1]) == int(mask is not None), (name, mask))
            rows[str(mask)] = dict(object=sha(obj), bytes=len(obj), counts=cpu[1])
            if mask == 31 and name in ("models", "choose", "records"):
                rows["sanitizers"] = ssa.harden.replay(area, data, gpu[0], mask=mask)
            if name == "models" and mask == 31:
                # Same request, no namespace change. Omit only the register pass.
                wrong = run_worker(area, data, "cpu", 23)
                journey.must_reject(lambda: equal(gpu, wrong), "different native replies")
                require(gpu[0][:-16] != wrong[0][:-16], "unchanged native object")
                rows["missing_registers"] = sha(wrong[0][:-16])
        require(rows["0"]["object"] == rows["None"]["object"], "instrumentation changed output")
        out[name] = dict(request=sha(data), rows=rows)
        print(name, "direct parity", flush=True)
    return out


def parity(rows):
    a, b = rows["cpu"], rows["gpu"]
    for key in ("objects", "counts", "binary"):
        require(a[key] == b[key], f"CPU/GPU mismatch in {key}")
    require(
        {k: v["request"] for k, v in a["physical"].items()}
        == {k: v["request"] for k, v in b["physical"].items()},
        "compiler request mismatch",
    )


def build(folder, work, package, expected, mode, shared, mask, probes):
    folder.mkdir()
    target = folder / "target"
    if mode not in WORKERS:
        row = sg.invoke(folder, work, target, package, mode)
        sg.inspect(row, folder, target, package, mode, expected, probes=probes)
        row["elapsed_ns"] = row["wall_ns"]
        return row

    def service_log(service):
        return (service.path / "stderr").read_text()

    if mode in shared:
        s = shared[mode]
        verify_service(s, mode)
        offset = len(s.rows())
        previous = len(service_log(s))
        row = sg.invoke(folder, work, target, package, "gpu", s, mask=mask)
        requests = s.completed(offset + len(sg.selected(package)))[offset:]
        row["elapsed_ns"] = row["wall_ns"]
    else:
        previous = 0
        with Service(
            folder / "daemon", executable=WORKERS[mode], **measure_source.service_args(package)
        ) as s:
            verify_service(s, mode)
            row = sg.invoke(folder, work, target, package, "gpu", s, mask=mask)
        requests = s.rows()
        row.update(elapsed_ns=s.stats["elapsed_ns"], service=s.stats)
    sg.inspect(
        row, folder, target, package, "gpu", expected, requests=requests, mask=mask, probes=probes
    )
    log = service_log(s)[previous:]
    stats = counters(log, mode, requests)
    if probes and len(requests) >= 2:
        altered = [dict(r) for r in requests]
        a, b = altered[:2]
        a["nonce"], b["nonce"] = b["nonce"], a["nonce"]
        journey.must_reject(lambda: counters(log, mode, altered), "counter nonce mismatch")
    require(
        len(stats) == len(requests) and all(dict(stat)["mask"] == mask for stat in stats),
        "missing policy counters",
    )
    row.update(counts=stats, worker=s.digest)
    return row


def compare(root, package):
    root.mkdir()
    if package == FROZEN:
        work, _ = graph.workspace(root / "source")
        expected = 0
    else:
        work = root / "source"
        expected = graphs.extra(work, "hir")
    result = {}
    disabled = {
        m: build(root / f"{m}-off", work, package, expected, m, {}, 0, True) for m in WORKERS
    }
    parity(disabled)
    result["off"] = disabled
    for cold in (True, False):
        label = "cold" if cold else "persistent"
        folder = root / label
        folder.mkdir()
        rounds = []
        shared = {}
        with ExitStack() as stack:
            if not cold:
                for m, worker in WORKERS.items():
                    shared[m] = stack.enter_context(
                        Service(
                            folder / m,
                            executable=worker,
                            warm=True,
                            **measure_source.service_args(package),
                        )
                    )
            for i, order in enumerate(confirmation.orders(random.Random(520023), MODES)):
                rows = {}
                for m in order:
                    area = folder / f"{i}-{m}"
                    area.mkdir()
                    copy = shutil.copytree(work, area / "source")
                    rows[m] = build(area / "build", copy, package, expected, m, shared, 31, i == 0)
                    measure_source.save(area / "result.json", rows[m])
                parity(rows)
                rounds.append(rows)
                print(
                    package,
                    label,
                    i,
                    {m: round(row["elapsed_ns"] / 1e6, 1) for m, row in rows.items()},
                    flush=True,
                )
        for service in shared.values():
            require(
                len(service.rows()) == len(rounds) * len(sg.selected(package)), "extra dispatch"
            )
        ratios = {
            m: sampling.summary([r[m]["elapsed_ns"] / r["gpu"]["elapsed_ns"] for r in rounds[1:]])
            for m in MODES[:-1]
        }
        result[label] = dict(
            rounds=rounds, ratios=ratios, services={m: s.stats for m, s in shared.items()}
        )
        measure_source.save(folder / "results.json", result[label])
    return result


def main():
    require(CPUS <= os.sched_getaffinity(0), "GX10 eight-core comparison budget unavailable")
    os.sched_setaffinity(0, CPUS)
    root = check.begin("source-flat-")
    try:
        results = dict(
            identity=identity(),
            before=baseline.snapshot(),
            cores=sorted(os.sched_getaffinity(0)),
            cargo_home=str(baseline.check_cargo_config(root)),
        )
        for key, action in [
            ("direct", direct),
            (FROZEN, lambda r: compare(r, FROZEN)),
            (GENERATED, lambda r: compare(r, GENERATED)),
            ("frozen-edits", lambda r: journey.frozen(r, worker=FLAT)),
            ("model-edits", lambda r: journey.generated(r, worker=FLAT)),
        ]:
            print(key, flush=True)
            results[key] = action(root / key)
            measure_source.save(root / "result.json", results)
        require(results["identity"] == identity(), "changed worker")
        results["after"] = baseline.snapshot()
        measure_source.save(root / "result.json", results)
        print(root, flush=True)
    except (Exception, SystemExit):
        (root / "failure.log").write_text(traceback.format_exc())
        raise


if __name__ == "__main__":
    main()
