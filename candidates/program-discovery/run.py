"""Measure exact toolchain discovery before both dependencies in fresh Cargo builds."""

import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import random
import runpy
import shutil
from statistics import median
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "candidates"
DRIVER = ROOT / "runs/program-discovery/driver"
LINKED = runpy.run_path(str(BASE / "program-linked/run.py"))
MODES = ("stock", "stock-pass", "stock-cache", "cpu", "cpu-cache", "gpu", "gpu-cache")
SPECS = {device: ("resolved", device, "native") for device in ("cpu", "gpu")}
DEPS = ("bench_input", "unicode_xid")
HOST = "aarch64-unknown-linux-gnu"


def union_us(events):
    """Cover overlapping probe intervals once."""
    end = total = 0
    for event in events:
        total += max(0, event["end_us"] - max(event["begin_us"], end))
        end = max(end, event["end_us"])
    return total


def trace(p, folder, row, mode, first, *, single_job=False):
    actions = sorted(
        (p.read(f) for f in folder.glob("discovery-*")), key=lambda a: a["begin_us"]
    )
    probes = [a for a in actions if a["kind"] != "exec"]
    calls = [a for a in actions if a["kind"] == "exec"]
    p.require([a["kind"] for a in probes] == ["version", "target", "version"], actions)
    results = (
        (["miss", "miss", "hit"] if first else ["hit"] * 3)
        if mode.endswith("-cache")
        else ["pass"] * 3
    )
    p.require([a["result"] for a in probes] == results, probes)
    p.require(
        all(
            a["reply"]
            and (a["probe_us"] == 0) == (a["result"] == "hit")
            and a["end_us"] - a["begin_us"] >= a["probe_us"]
            for a in probes
        ),
        probes,
    )
    p.require(all(a["command"][0] == str(p.cargo.STOCK) for a in actions), folder)
    names = [a["command"][a["command"].index("--crate-name") + 1] for a in calls]
    p.require(
        len(names) == 4 and set(names) == p.cargo.UNITS
        and names[-1] == "compiler"
        and names.index("unicode_xid") < names.index("rustc_lexer")
        # With one Cargo job the independent scalar may follow the lexer.
        and (single_job or set(names[:2]) == set(DEPS)),
        names,
    )
    p.require(max(a["end_us"] for a in probes) <= calls[0]["begin_us"], actions)
    times = {name: a["begin_us"] * 1000 for name, a in zip(names, calls)}
    for name, action in zip(names, calls):
        if row["dispatch"]:
            p.require(
                p.read(folder / (name + ".dispatch"))["command"] == action["command"]
                and times[name] <= row["dispatch"][name],
                (folder, name),
            )
    row.update(
        probes=probes,
        probe_exec_ns=sum(a["probe_us"] for a in probes) * 1000,
        probe_wall_ns=union_us(probes) * 1000,
        wrapper_dispatch=times,
    )


def dispatch(p, row):
    start = row["start_ns"] + row["elapsed_ns"] - row["cargo_ns"]
    end = start + row["cargo_ns"]
    row["cargo_start_ns"] = start
    # Compare like boundaries for both native variants. For stock only the
    # outer wrapper can observe the invocations. Raw stock stays untouched.
    times = row["dispatch"] or row.get("wrapper_dispatch")
    if times:
        p.require(all(start <= times[k] <= end for k in DEPS), row["tag"])
        first = min(times[k] for k in DEPS)
        row.update(
            first_ns=first - start,
            both_ns=max(times[k] for k in DEPS) - start,
            launch_to_first_ns=first - end + row["total_ns"],
        )
        row.update({name + "_ns": times[name] - start for name in DEPS})
        if "probes" in row:
            p.require(start <= row["probes"][0]["begin_us"] * 1000, row["tag"])
            row["outside_probes_ns"] = row["first_ns"] - row["probe_wall_ns"]


def controls(p, root, cache, probes):
    """Replay the recorded warm probes while the owning service is alive."""
    folder = root / ("check-" + cache.name)
    folder.mkdir()

    def invoke(action, argv=None, stdin=b"", **changes):
        env = dict(action["env"], DISCOVERY_CACHE=str(cache), DISCOVERY_LOG=str(folder))
        env.update(changes)
        return subprocess.run(
            [DRIVER, *(argv or action["command"])],
            env=env,
            input=stdin,
            cwd=folder,
            capture_output=True,
            timeout=20,
        )

    for action in probes:
        replay = invoke(action)
        p.require(
            not replay.returncode
            and not replay.stderr
            and replay.stdout == action["reply"].encode(),
            (folder, replay),
        )
    target = probes[1]

    def reject(expected, **changes):
        proc = invoke(target, **changes)
        p.require(
            proc.returncode and not proc.stdout and expected.encode() in proc.stderr,
            proc,
        )
        return proc.stderr.decode().strip()

    failures = dict(
        stdin=reject("empty discovery stdin", stdin=b"fn main(){}"),
        flags=reject("stale discovery", RUSTFLAGS="-Copt-level=1"),
        target=reject("stale discovery", CARGO_BUILD_TARGET="other"),
        sysroot=reject("sysroot disagree", DISCOVERY_SYSROOT=str(folder)),
        compiler=reject("unexpected rustc", DISCOVERY_RUSTC=str(DRIVER)),
    )
    # Corrupt a copy only, so the benchmark cache stays intact.
    damaged = folder / "damaged"
    shutil.copytree(cache, damaged)
    path = damaged / "target"
    original = path.read_bytes()
    path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    failures["response"] = reject("damaged discovery", DISCOVERY_CACHE=str(damaged))
    if not target["env"]["DISCOVERY_NEXT"]:
        args = [*target["command"], "--cfg", "discovery_other"]
        changed = invoke(target, argv=args)
        p.require(
            not changed.returncode
            and b"discovery_other" in changed.stdout
            and not changed.stderr,
            changed,
        )
        # A compiler exiting successfully with warnings must not populate a cache.
        fake = folder / "bin/rustc"
        fake.parent.mkdir()
        (folder / "lib/rustlib" / HOST / "lib").mkdir(parents=True)
        for label, script in (
            ("diagnostic", "echo warning >&2"),
            ("failure", "exit 1"),
        ):
            fake.write_text("#!/bin/sh\necho output\n" + script + "\n")
            fake.chmod(0o700)
            empty = folder / label
            empty.mkdir()
            failures[label] = reject(
                "failed or produced diagnostics",
                argv=[str(fake), "-vV"],
                RUSTC=str(fake),
                DISCOVERY_RUSTC=str(fake),
                DISCOVERY_SYSROOT=str(folder),
                DISCOVERY_CACHE=str(empty),
            )
            p.require(not list(empty.iterdir()), empty)
    return failures


def verify(p, rows):
    reference = rows["stock-pass"]["probes"]
    native = rows["cpu"]
    for row in rows.values():
        p.require(row["output"] == rows["stock"]["output"], row["tag"])
        if "probes" in row:
            p.require(
                [(a["command"], a["reply"]) for a in row["probes"]]
                == [(a["command"], a["reply"]) for a in reference],
                row["tag"],
            )
        if "physical" in row:
            p.require(
                row["binary"] == native["binary"] and row["inner"] == native["inner"],
                row["tag"],
            )
            for stage, keys in (
                ("physical", ("request", "object")),
                ("receipt", ("archive", "packet", "metadata", "object")),
            ):
                p.require(
                    all(row[stage][k] == native[stage][k] for k in keys),
                    (row["tag"], stage),
                )
        else:
            p.require(row["binary"] == rows["stock"]["binary"], row["tag"])


def summarize(groups):
    summary = {}
    for mode in MODES:

        def mid(f):
            return median(f(g[mode], g["stock"]) for g in groups)

        m = summary[mode] = dict(
            speedup=mid(lambda r, s: s["total_ns"] / r["total_ns"]),
            runtime_ratio=mid(
                lambda r, s: r["runtime_median_ns"] / s["runtime_median_ns"]
            ),
        )
        for factor in (2, 10):
            m[f"gap_{factor}x_ms"] = mid(
                lambda r, s: (r["total_ns"] - s["total_ns"] / factor) / 1e6
            )
        if mode.endswith("-cache"):
            plain = mode.removesuffix("-cache")
            m["dispatch_fraction_of_stock"] = mid(
                lambda r, s: r["launch_to_first_ns"] / s["total_ns"]
            )
            m["paired_saving_ms"] = median(
                (g[plain]["total_ns"] - g[mode]["total_ns"]) / 1e6 for g in groups
            )
        for key in (
            "total",
            "cargo",
            "runtime_median",
            "first",
            "both",
            "launch_to_first",
            *DEPS,
            "probe_exec",
            "probe_wall",
            "outside_probes",
            "cache_setup",
        ):
            if key + "_ns" in groups[0][mode]:
                m[key + "_ms"] = mid(lambda r, s: r[key + "_ns"] / 1e6)
    return summary


def screen(p, root, report, pie, count, steady=None):
    phase = "steady" if steady else "cold"
    groups = report[phase] = []
    rng = random.Random(160 + int(bool(steady)))
    for i in range(count + 1):
        rows = {}
        for mode in rng.sample(MODES, len(MODES)):
            tag = f"{phase}-{i}-{mode}"
            spec = SPECS.get(mode.split("-")[0])
            cache = root / ("cache-" + (mode if steady else tag))
            first = not steady or not i
            with ExitStack() as stack:
                state = None
                if spec:
                    state = steady or stack.enter_context(
                        p.session(root, report, tag, [spec], pie=pie)
                    )
                discovery = None
                setup_ns = 0
                if mode.endswith(("-pass", "-cache")):
                    shared = mode.endswith("-cache")
                    discovery = dict(
                        RUSTC_WRAPPER=str(DRIVER),
                        DISCOVERY_TARGET=HOST,
                        DISCOVERY_SYSROOT=str(p.control.SYSROOT),
                        DISCOVERY_CACHE=str(cache) if shared else "",
                    )
                    if shared and first:
                        start = p.clock()
                        cache.mkdir(mode=0o700)
                        setup_ns = p.clock() - start
                row = rows[mode] = p.attempt(
                    root,
                    report,
                    tag,
                    spec or "stock",
                    state,
                    measure=i > 0,
                    cold=not steady,
                    discovery=discovery,
                )
            folder = root / "attempts" / tag
            if discovery:
                row["cache_setup_ns"] = setup_ns
                if not state or steady:
                    row["total_ns"] += setup_ns
                trace(p, folder, row, mode, first)
                if mode.endswith("-cache"):
                    p.require(
                        {f.name for f in cache.iterdir()} == {"version", "target"},
                        cache,
                    )
            if state:
                if not steady:
                    row["shutdown_ns"] = state[3]["shutdown_ns"]
                row.pop("text_bytes", None)
                LINKED["archives"](
                    p, root / "targets" / tag / "release/compiler", folder, row
                )
            dispatch(p, row)
            p.write(folder / "sample.json", row)
        verify(p, rows)
        groups.append(rows)
        p.write(root / "progress.json", report)
    report[phase + "_medians"] = summarize(groups[1:])
    print(phase, report[phase + "_medians"], flush=True)
    if steady:
        report["controls"] = {
            m: controls(p, root, root / ("cache-" + m), groups[-1][m]["probes"])
            for m in MODES
            if m.endswith("-cache")
        }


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
    pie = LINKED["runtime"](p)

    def tools():
        p.require(
            p.control.output(DRIVER, "--version") == p.control.worker_sources(),
            "stale discovery driver",
        )
        return {
            "driver": p.wrapper.digest(DRIVER),
            "runtime": LINKED["runtime"](p),
            "libraries": [link["identity"](Path(v)) for v in pie.values()],
        }

    report.update(
        checkout=identity if checkout else None,
        discovery_tools=tools(),
        smoke=smoke,
        prepared_external_unicode_pin=True,
        prepared_setup_ms=report["pin_ns"] / 1e6,
    )
    print(
        "prepared external Unicode pin",
        report["prepared_setup_ms"],
        "ms outside measured builds",
    )
    if not smoke:
        screen(p, root, report, pie, 3)
    with p.session(root, report, "persistent", list(SPECS.values()), pie=pie) as state:
        screen(p, root, report, pie, 1 if smoke else 3, state)
    p.require(
        (not checkout or checkout() == identity)
        and tools() == report["discovery_tools"],
        "changed inputs",
    )
    p.write(root / "results.json", report)
    print(root / "results.json", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--development", action="store_true")
    main(**vars(parser.parse_args()))
