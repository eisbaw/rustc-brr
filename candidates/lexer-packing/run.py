"""Profile guarded QIN4/5 export and consume both typed encodings on GX10."""
import importlib.util
import json
import os
from pathlib import Path
import random
import re
import shutil
from statistics import median
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-native"))
spec = importlib.util.spec_from_file_location("native", HERE.parent / "lexer-native/run.py")
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)
from inputs import invoke, write, STOCK, FORK, require, control, sha, FLAGS, unicode_source
from image import Image

projection = native.lowering.projection
POLICIES = {
    "standard": ("QIN5", {}),
    "fast": ("QIN5", {"RUSTC_GPU_QUERY_FAST": "1"}),
    "resolved": ("QIN4", {}),
    "canonical": ("QIN4", {"RUSTC_GPU_QUERY_CANONICAL": "1"}),
}


def compare(d):
    reference, optimized = (Image(d / (name + ".qin")) for name in ("standard", "fast"))
    for table in ("owners", "crates", "nodes", "args", "traits", "bodies", "operands", "edges",
                  "imports", "decls", "types", "sites", "parameters", "bindings", "patterns",
                  "captures", "fields", "projections", "adjustments"):
        require(getattr(reference, table) == getattr(optimized, table), table)

    def decode(image, field, offsets):
        return [tuple(image.text(v) if k in offsets else v for k, v in enumerate(row))
                for row in getattr(image, field)]

    require(decode(reference, "files", (2, 3)) == decode(optimized, "files", (2, 3)), "source identity")
    # Path spelling is diagnostic. Compare the declaration and container identities,
    # intrinsic method names, arities and every structural type parameter.
    def declarations(image):
        return [(c[:4], image.text(c[4]), c[8]) for c in image.candidates]

    require(declarations(reference) == declarations(optimized), "method declarations")
    changes = {i: 0 for i in (0, 1, 3, 6, 7)}
    for left, right in zip(reference.typed, optimized.typed, strict=True):
        for i, (x, y) in enumerate(zip(left, right, strict=True)):
            if i in changes:
                require(bool(x) == bool(y), (i, x, y))
                changes[i] += reference.text(x) != optimized.text(y)
            else:
                require(x == y, (i, x, y))
    require(len(reference.bodies) == 74 and len(reference.captures) == 8, "coverage")
    return dict(typed_spelling_changes=changes, types=len(reference.types),
                sites=len(reference.sites), declarations=len(reference.candidates))


def samples(d, flags, rng):
    # The first pair warms filesystem and compiler caches. Diagnostic timing
    # and query recording happen in extra processes after all six groups.
    rows = {name: [] for name in POLICIES}
    orders = []
    for i in range(6):
        order = rng.sample(list(POLICIES), len(POLICIES))
        orders.append(order)
        for name in order:
            mode, env = POLICIES[name]
            tag = f"{name}-{i}" if i else name
            row = projection.project(d, FORK, flags, tag, mode, extra=env)
            path = d / (tag + ".qin")
            row.update(sha=sha(path.read_bytes()), bytes=path.stat().st_size)
            if i:
                require(row["sha"] == rows[name][0]["sha"], tag)
                path.unlink()
            rows[name].append(row)
    medians = {k: {field: median(row[field] for row in values[1:])
                   for field in ("process_us", "prepare_us", "bytes")} for k, values in rows.items()}
    gains = [1 - trial["prepare_us"] / baseline["prepare_us"]
             for baseline, trial in zip(rows["standard"][1:], rows["fast"][1:], strict=True)]
    print(d.parent.name, medians, "paired reduction", median(gains), flush=True)
    return dict(orders=orders, samples=rows, medians=medians, gains=gains, reduction=median(gains))


def diagnostics(d, flags, timing):
    report = {}
    for name, (mode, env) in POLICIES.items():
        diag = d.parent / name / "lexer"
        diag.mkdir(parents=True)
        projection.project(diag, FORK, flags, "detail", mode,
                           extra={**env, "RUSTC_GPU_QUERY_TIMING": "1"})
        line, = [s for s in (diag / "detail.err").read_text().splitlines() if s.startswith("QIN_DETAIL ")]
        detail = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", line)}
        require(detail["fast"] == int(name == "fast"), detail)
        projection.project(diag, FORK, flags, "trace", mode, extra=env, trace=True)
        for tag in ("detail", "trace"):
            require(sha((diag / (tag + ".qin")).read_bytes()) == timing["samples"][name][0]["sha"],
                    (name, tag, "changed diagnostic projection"))
        counts = (projection.providers(diag) if mode == "QIN5" else
                  projection.resolved.check_providers(diag)["queries"])
        row = report[name] = dict(timing=detail, providers=counts)
        if name in ("fast", "canonical"):
            faults = {"thir": "thir_body", "mir": "mir_built", "loan": "mir_borrowck",
                      "mono": "collect_and_partition_mono_items"}
            if mode == "QIN4":
                faults["host"] = "typeck_root"
            for key, query in faults.items():
                projection.project(diag, FORK, flags, key, mode, extra=env,
                                   fault="forbidden host query " + query)
            row["faults"] = faults
    return report


def graph(root, d):
    # Independent validation of all lowered records, including unselected bodies.
    results = {}
    for name in ("standard", "fast"):
        path = d / (name + ".qin")
        output = d / (name + ".lir")
        invoke(d, "mir-" + name, [root / "mir", path, output])
        mod = native.lowering.verify.Module(output)
        require(len(mod.functions) == 74 and not any(f.error for f in mod.functions), name)
        results[name] = sha(mod.payload)
    require(results["fast"] == results["standard"], results)
    return results


def execute(root, d, name, stock):
    path = d / (name + ".qin")
    results = {}
    for mode in ("cpu", "gpu"):
        tag = name + "-" + mode
        obj = d / (tag + ".o")
        wall, _ = invoke(d, tag, [root / mode, path, obj, "12"])
        row = results[mode] = json.loads((d / (tag + ".out")).read_text())
        require(row["error"] == 0 and sorted(row["bodies"]) == native.BODIES and
                len(row["samples_us"]) == 12 and row["upload_bytes"] == path.stat().st_size, row)
        cold = d / (tag + "-cold.o")
        cold_us, _ = invoke(d, tag + "-cold", [root / mode, path, cold, "1"])
        require(cold.read_bytes() == obj.read_bytes(), "one-shot object changed")
        row.update(sha=sha(obj.read_bytes()), process_us=wall, cold_us=cold_us,
                   warm_us=median(row["samples_us"][1:]))
        client = row["client"] = native.execute(d, tag, [f"-Clink-arg={obj}"])
        require(client["result"] == stock["result"], tag)
        if mode == "gpu":
            invoke(d, tag + "-nm", ["nm", "-S", obj])
            names = [s.split()[-1] for s in (d / (tag + "-nm.out")).read_text().splitlines() if " T " in s]
            require(len(set(names)) == len(native.BODIES), names)
            row["traps"] = [native.require_trap(d / ("exe-" + tag), d / ("trap-" + tag + s), s)
                            for s in names]
    return results


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="lexer-packing-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    info["workers"] = native.lowering.compile_workers(root, HERE.parent / "lexer-parallel/worker.cu")
    invoke(root, "build-mir", ["g++", "-x", "c++", "-O3", "-std=c++17", "-fno-strict-aliasing",
                               HERE.parent / "lexer-mir/worker.cu", "-o", root / "mir"])
    info["mir"] = sha((root / "mir").read_bytes())
    os.sched_setaffinity(0, {6})
    info["cpu"] = sorted(os.sched_getaffinity(0))
    write(root / "identity.json", info)
    report = {}
    rng = random.Random(96)
    for case in ("original", "edited", "loan"):
        d = root / case / "lexer"
        row = report[case] = native.prepare(d, case)
        lib = unicode_source("rustc_lexer", "0.1.0") if case == "original" else d.parent / "src/lib.rs"
        flags = [lib, "--crate-name=rustc_lexer", "--edition=2018", *FLAGS[1:],
                 "--extern", f"unicode_xid={d}/libunicode_xid.rlib", "--crate-type=lib"]
        if case == "loan":
            row["fast"] = projection.project(d, FORK, flags, "fast", extra=POLICIES["fast"][1])
            for name in ("QIN5", "fast"):
                invalid = root / ("loan-" + name) / "lexer"
                invalid.mkdir(parents=True)
                shutil.copyfile(d / (name + ".qin"), invalid / "QIN5.qin")
                for mode in ("cpu", "gpu"):
                    result = row[name + "-" + mode] = native.compile_graph(invalid, mode, error=499)
                    require(result["E0499"] == row["E0499"], case)
            continue
        timing = row["timing"] = samples(d, flags, rng)
        require(timing["samples"]["standard"][0]["sha"] == row["image"], case)
        row["comparison"] = compare(d)
        row["graph"] = graph(root, d)
        if case == "original":
            row["diagnostics"] = diagnostics(d, flags, timing)
        objects = set()
        for name in ("standard", "fast"):
            row[name] = execute(root, d, name, row["stock"])
            for mode in ("cpu", "gpu"):
                worker = row[name][mode]
                objects.add(worker["sha"])
                worker["process_sum_us"] = timing["medians"][name]["process_us"] + worker["cold_us"]
        require(len(objects) == 1, objects)
        write(root / "progress.json", report)

    a, b = report["original"], report["edited"]
    changes = [(x, y) for x, y in zip(a["stock"]["result"], b["stock"]["result"], strict=True) if x != y]
    require(changes == [("10 0", "78 0")] and a["fast"]["gpu"]["sha"] != b["fast"]["gpu"]["sha"]
            and a["stock"]["checksum"] != b["stock"]["checksum"], changes)
    stale = root / "wrong-core/lexer"
    stale.mkdir(parents=True)
    path = stale / "QIN5.qin"
    shutil.copyfile(root / "original/lexer/fast.qin", path)
    native.guards.distort_core(path)
    for mode in ("cpu", "gpu"):
        row = report["wrong-core-" + mode] = native.compile_graph(stale, mode, error=95)
        require(not row["bodies"], row)
    trace = root / "trace-input"
    trace.mkdir()
    shutil.copyfile(root / "original/lexer/fast.qin", trace / "QIN5.qin")
    kernels = [*native.KERNELS[:4], "collect", *native.KERNELS[4:]]
    report["device"] = native.profile(root, trace, a["fast"]["gpu"], kernels)
    write(root / "results.json", report)
    print("verified", changes, "kernel µs", report["device"]["kernel_us"])


if __name__ == "__main__":
    main()
