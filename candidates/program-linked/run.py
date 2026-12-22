"""Fresh GX10 Cargo builds with a resident compiler and AArch64 final linker."""

import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import random
import re
import runpy
import shutil
from statistics import median
import subprocess
import sys

BASE = Path(__file__).resolve().parents[1]


def runtime(p):
    loader = Path(
        (Path(os.environ["NIX_BINTOOLS"]) / "nix-support/dynamic-linker")
        .read_text()
        .strip()
    )
    (std,) = (
        p.control.SYSROOT.resolve() / "lib/rustlib/aarch64-unknown-linux-gnu/lib"
    ).glob("libstd-*.so")
    return dict(
        PIE_LOADER=str(loader),
        PIE_STD=str(std),
        PIE_GCC=p.control.output("gcc", "-print-file-name=libgcc_s.so.1"),
        PIE_LIBC=str(loader.parent / "libc.so.6"),
    )


def archives(p, exe, folder, row):
    import probes

    log = (folder / "program.err").read_text()
    (inner,) = re.findall(r"^GPU PIE inner request=(\w+)$", log, re.M)
    packets = re.findall(
        r"^GPU PIE archive crate=(\w+) checksum=(\w+) path=(.+)$", log, re.M
    )
    p.require(
        [v[0] for v in packets] == ["rustc_lexer", "unicode_xid", "bench_input"],
        packets,
    )
    paths = []
    command = row["program"]["command"]
    deps = Path(command[command.index("--out-dir") + 1])
    for name, checksum, path in packets:
        (f,) = deps.glob("lib" + name + "-*.rlib")
        p.require(
            str(f) == path and f"{probes.checksum(f.read_bytes()):016x}" == checksum,
            path,
        )
        paths.append(f)
    physical = row["physical"]
    p.require(
        physical["magic"] == "31454950"
        and physical["elf"] == exe.stat().st_size
        and physical["object"] == f"{probes.checksum(exe.read_bytes()):016x}"
        and row["binary"] == p.wrapper.digest(exe),
        folder,
    )
    row["inner"] = inner
    return paths


def screen(root, report, p, pie, variants, steady=None):
    kind = "steady" if steady else "cold"
    groups = report[kind] = []
    rng = random.Random(156 + int(bool(steady)))
    names = ["stock", "disabled", *variants]
    for i in range(4):
        rows = {}
        for name in rng.sample(names, len(names)):
            tag = f"{kind}-{i}-{name}"
            spec = variants.get(name)
            fused = name.endswith("-pie")
            with ExitStack() as stack:
                state = None
                if spec:
                    state = (
                        steady[fused]
                        if steady
                        else stack.enter_context(
                            p.session(
                                root, report, tag, [spec], pie=pie if fused else None
                            )
                        )
                    )
                r = rows[name] = p.attempt(
                    root,
                    report,
                    tag,
                    spec or name,
                    state,
                    measure=i > 0,
                    cold=not steady,
                )
            if spec:
                if not steady:
                    p.require(
                        r["total_ns"]
                        == r["start_ns"] + r["elapsed_ns"] - r["launch_ns"],
                        tag,
                    )
                    r["shutdown_ns"] = state[3]["shutdown_ns"]
                if fused:
                    # This PIE has no .text section. GNU size reports only
                    # the named sections and misses the executable code.
                    r.pop("text_bytes", None)
                    archives(
                        p,
                        root / "targets" / tag / "release/compiler",
                        root / "attempts" / tag,
                        r,
                    )
                ref = report["linked" if fused else "traces"][spec[0]]["row"]
                p.require(
                    r["binary"] == ref["binary"] and r.get("inner") == ref.get("inner"),
                    tag,
                )
                for stage, keys in (
                    ("physical", ("request", "object")),
                    ("receipt", ("archive", "packet", "metadata", "object")),
                ):
                    p.require(
                        all(r[stage][k] == ref[stage][k] for k in keys), (tag, stage)
                    )
                p.write(root / "attempts" / tag / "sample.json", r)
        p.require(
            all(r["output"] == rows["stock"]["output"] for r in rows.values()), kind
        )
        groups.append(rows)
        p.write(root / "progress.json", report)
    summary = report[kind + "_medians"] = {}
    for name in names:

        def mid(f):
            return median(f(g[name], g) for g in groups[1:])

        m = summary[name] = dict(
            total_ms=mid(lambda r, g: r["total_ns"] / 1e6),
            speedup=mid(lambda r, g: g["stock"]["total_ns"] / r["total_ns"]),
            runtime_ratio=mid(
                lambda r, g: r["runtime_median_ns"] / g["stock"]["runtime_median_ns"]
            ),
            gap_10x_ms=mid(
                lambda r, g: (r["total_ns"] - g["stock"]["total_ns"] / 10) / 1e6
            ),
        )
        if name in variants:
            m.update(
                lexer_ms=mid(lambda r, g: r["service_ns"] / 1e6),
                lexer_worker_ms=mid(lambda r, g: r["worker_ns"] / 1e6),
                consumer_pre_ms=mid(
                    lambda r, g: (
                        (r["physical"]["sent"] * 1000 - r["program"]["begin_ns"]) / 1e6
                    )
                ),
                consumer_worker_ms=mid(
                    lambda r, g: (
                        (r["physical"]["complete"] - r["physical"]["begin"]) / 1e3
                    )
                ),
                consumer_post_ms=mid(
                    lambda r, g: (
                        (r["program"]["end_ns"] - r["physical"]["finish"] * 1000) / 1e6
                    )
                ),
            )
        if name.endswith("-gpu-pie"):
            m.update(
                cpu_ratio=mid(
                    lambda r, g: (
                        g[name.replace("-gpu-", "-cpu-")]["total_ns"] / r["total_ns"]
                    )
                ),
                static_ratio=mid(
                    lambda r, g: (
                        g[name.replace("-pie", "-gnu")]["total_ns"] / r["total_ns"]
                    )
                ),
            )
        print(kind, name, m, flush=True)


def compare(p, link, pie, exe, d, obj, libs):
    """Relink a separately captured code object and reach both modules in the actual PIE."""
    oracle = d / "replay"
    with link["worker"]([link["TOOLS"] / "cpu", *pie.values()]) as worker:
        result = link["request"](worker, [obj, *libs], oracle)
    p.require(exe.read_bytes() == oracle.read_bytes(), ("PIE mismatch", d))
    return dict(result, **link["inspect"](exe, result, d))


def edit_probe(p, link, pie):
    def probe(exe, folder, row):
        import probes

        libs = archives(p, exe, folder, row)
        d = folder / "diagnostic"
        d.mkdir()
        job = p.read(folder / "compiler.dispatch")
        cmd = row["program"]["command"].copy()
        cmd[cmd.index("--out-dir") + 1] = str(d)
        env = p.cargo.delivery.build_env(d)
        env.update(p.program_env(p.resident.check.capture(d)))
        subprocess.run(
            cmd, cwd=job["cwd"], check=True, env=env, capture_output=True, timeout=60
        )
        req = (d / "request").read_bytes()
        reply = (d / "reply").read_bytes()
        obj = d / "consumer.o"
        obj.write_bytes(reply[:-16])
        p.require(row["inner"] == f"{probes.checksum(req):016x}", folder)
        result = compare(p, link, pie, exe, d, obj, libs)

        # Both modules place their functions in one text section. Use section-relative
        # offsets from the original symbols to reach the Rust entry and cursor as well.
        def addresses(file):
            return {
                s: int(a, 16)
                for a, t, s in (
                    line.split()
                    for line in p.control.output(
                        "nm", "--defined-only", file
                    ).splitlines()
                )
                if t in ("t", "T")
            }

        app = addresses(obj)
        (main,) = [s for s in app if s.endswith("8compiler4main")]
        lexer = d / "lexer.o"
        (member,) = [
            s
            for s in p.control.output("ar", "t", libs[0]).splitlines()
            if s.endswith(".o")
        ]
        lexer.write_bytes(subprocess.check_output(["ar", "p", libs[0], member]))
        lex = addresses(lexer)
        alt = dict(
            result,
            main=result["main"] + app[main] - app["main"],
            lexer=result["lexer"] + lex["gpu_advance_token"] - lex["gpu_rust_62"],
        )
        (d / "extra").mkdir()
        result["extra"] = link["inspect"](exe, alt, d / "extra")
        return result

    return probe


def proof(root, report, p, pie, link):
    import probes

    gnu = link["gnu"]
    std = Path(pie["PIE_STD"])
    loader = Path(pie["PIE_LOADER"])
    report["verification"] = {}
    for policy, trace in report["linked"].items():
        row = trace["row"]
        exe = root / "targets" / row["tag"] / "release/compiler"
        libs = archives(p, exe, root / "attempts" / row["tag"], row)
        src = root / "proof" / policy / "native"
        ref = report["traces"][policy]["row"]
        p.require(
            row["inner"] == ref["physical"]["request"]
            and row["import"] == ref["import"]
            and all(
                f.read_bytes()
                == (
                    root / "targets" / ref["tag"] / "release/deps" / f.name
                ).read_bytes()
                for f in libs
            ),
            policy,
        )
        d = root / "proof" / policy / "linked"
        d.mkdir()
        obj = src / "native.o"
        trial = report["verification"][policy] = compare(
            p, link, pie, exe, d, obj, libs
        )
        trial["panic"] = probes.panic(d, exe)
        trial["gnu_shared"] = []
        for i in range(4):
            oracle, rec = gnu["link"](d / f"gnu-{i}", obj, libs, std, [], True)
            trial["gnu_shared"].append(rec)
            p.cargo.check_binary(oracle.parent, oracle, rec, 0, False, False, False)
        for tag, path in (("cuda", exe), ("gnu", oracle)):
            observed = link["verify"](path, std, loader, d / tag, rec["allocators"])
            p.require(
                sorted(observed["libraries"].values(), key=lambda x: x["path"])
                == sorted(report["libraries"], key=lambda x: x["path"]),
                tag,
            )
            trial[tag] = observed
        p.write(root / "progress.json", report)

    # Recompile the same consumer with a single panic-after-acquisition witness.
    d = root / "proof" / "cleanup-linked"
    project = d / "compiler/src"
    project.mkdir(parents=True)
    shutil.copyfile(root / "proof/typed/cleanup/cleanup.rs", project / "main.rs")
    row = report["linked"]["typed"]["row"]
    args = row["program"]["command"]
    deps = Path(args[args.index("--out-dir") + 1])
    out = d / "deps"
    out.mkdir()
    for path in deps.glob("lib*"):
        shutil.copyfile(path, out / path.name)
    cmd = [s.replace(str(deps), str(out)) for s in args]
    worker = p.resident.Service(
        d / "worker", slots=1, executable=root / "shared/gpu", warm=True
    )
    worker.settings.update(pie)
    worker.pie = True
    with worker:
        env = p.cargo.delivery.build_env(d)
        env.update(p.program_env(p.resident.CLIENT, worker))
        run = subprocess.run(cmd, cwd=d, env=env, capture_output=True, timeout=60)
        (d / "program.err").write_bytes(run.stderr)
        p.require(not run.returncode, run.stderr[-900:])
        (physical,) = worker.rows()
        (exe,) = [f for f in out.glob("compiler-*") if not f.suffix]
        actual = dict(
            binary=p.wrapper.digest(exe), physical=physical, program=dict(command=cmd)
        )
        archives(p, exe, d, actual)
        actual["panic"] = probes.panic(d, exe, True)
        report["verification"]["cleanup"] = actual


def main(smoke, development):
    if any(key in os.environ for key in ("RUSTC_GPU_INLINE_MIR", "RUSTC_GPU_PIE")):
        raise RuntimeError("inherited compiler overrides")
    checkout = None
    if not (smoke or development):
        sys.path.insert(0, str(BASE / "lexer-replay"))
        checkout = runpy.run_path(str(BASE / "lexer-replay/run.py"))["checkout"]
        identity = checkout()
    p = runpy.run_path(str(BASE / "original-program/run.py"))["program"]
    link = runpy.run_path(str(BASE / "program-link/run.py"))
    root, report = p.setup(original_mir=True, linked=True)
    pie = runtime(p)
    report.update(
        checkout=identity if checkout else None,
        runtime=pie,
        libraries=[link["identity"](Path(v)) for v in pie.values()],
    )
    variants = {
        f"{k}-{d}-{linker}": (k, d, "native")
        for k in p.POLICIES
        for d in p.DEVICES
        for linker in ("gnu", "pie")
        if d == "gpu" or linker == "pie"
    }
    native = list(dict.fromkeys(variants.values()))
    report["linked"] = {}
    for policy in p.POLICIES:
        trace = report["linked"][policy] = p.profile(root, report, policy, pie=pie)
        row = trace["row"]
        archives(
            p,
            root / "targets" / row["tag"] / "release/compiler",
            root / "attempts" / row["tag"],
            row,
        )
        p.write(root / "attempts" / row["tag"] / "sample.json", row)
        p.write(root / "progress.json", report)
    if smoke:
        return
    report["traces"] = {k: p.profile(root, report, k) for k in p.POLICIES}
    screen(root, report, p, pie, variants)
    with (
        p.session(root, report, "persistent", native, pie=pie) as fused,
        p.session(
            root, report, "static", [s for s in native if s[1] == "gpu"]
        ) as static,
    ):
        screen(root, report, p, pie, variants, {True: fused, False: static})
    import probes

    report["proof"] = probes.probe(root, report, p)
    proof(root, report, p, pie, link)
    edited = runpy.run_path(str(BASE / "compiler-replay/edits.py"))["edited"]
    with p.session(root, report, "incremental", native, pie=pie) as state:
        edited(root, report, p, state, linked_probe=edit_probe(p, link, pie))
    runpy.run_path(str(BASE / "original-journey/run.py"))["reconcile"](root, report, p)
    p.require(
        (not checkout or checkout() == identity)
        and runtime(p) == pie
        and report["libraries"] == [link["identity"](Path(v)) for v in pie.values()],
        "changed inputs",
    )
    p.write(root / "results.json", report)
    print(root / "results.json", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--development", action="store_true")
    main(**vars(parser.parse_args()))
