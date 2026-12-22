"""Measure live CPU borrow-checking intervals for trusted frozen GX10 units."""

from collections import defaultdict
import json
import os
from pathlib import Path
import shlex
import statistics
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "live-regions"))
from build import BASE, build, control, replace
from experiment import CORE, POOL, check, digest, logs, options, save

# Mark strictly nested rustc self-profile scopes. Retain the original body
# and run every path with the CPU control selected.
SCOPES = {
    "lib.rs": [
        (
            "prepare",
            "    let infcx = BorrowckInferCtxt::new(tcx, def,",
            "    let mut body_owned = input_body.clone();",
        ),
        (
            "regions",
            "    let mut body_owned = input_body.clone();",
            "    let location_table = PoloniusLocationTable::new(body);",
        ),
        (
            "moves",
            "    let location_table = PoloniusLocationTable::new(body);",
            "    // Run the MIR type-checker.",
        ),
        (
            "mir_types",
            "    // Run the MIR type-checker.",
            "    CollectRegionConstraintsResult {\n        infcx,\n        body_owned,\n        promoted,\n        move_data,\n        borrow_set,\n        location_table,\n        location_map,\n        universal_region_relations,\n        region_bound_pairs,",
        ),
        (
            "nll",
            "    // Compute non-lexical lifetimes using",
            "    // Dump MIR results into a file",
        ),
        (
            "flow",
            "    let flow_results = get_flow_results(",
            "    visit_results(\n        body,",
        ),
        (
            "check",
            "    visit_results(\n        body,",
            "    mbcx.report_move_errors();",
        ),
    ],
    "type_check/mod.rs": [
        (
            "bounds",
            "    let CreateResult {",
            "    debug!(?normalized_inputs_and_output);",
        ),
        (
            "visit",
            "    typeck.visit_body(body);",
            "    typeck.equate_inputs_and_outputs(&normalized_inputs_and_output);",
        ),
        (
            "signature",
            "    typeck.equate_inputs_and_outputs(&normalized_inputs_and_output);",
            "    liveness::generate(&mut typeck, &location_map, move_data);",
        ),
        (
            "live",
            "    liveness::generate(&mut typeck, &location_map, move_data);",
            "    let polonius_context = typeck.polonius_context;",
        ),
    ],
    "nll.rs": [
        (
            "scc",
            "    let lowered_constraints = compute_sccs_applying_placeholder_outlives_constraints(\n        constraints,",
            "    // If requested, emit legacy polonius facts.",
        ),
    ],
    "region_infer/region_context.rs": [
        (
            "propagation",
            "        let tick=Instant::now();",
            "        let mut errors_buffer = RegionErrors::new(infcx.tcx);",
        ),
    ],
}
PACKAGES = {
    "rustc_lexer": "compiler",
    "itertools": "generic",
    "serde_core": "derive-json",
}


def instrument(src):
    for file, scopes in SCOPES.items():
        path = src / file
        tcx = "tcx" if file == "lib.rs" else "infcx.tcx"
        for label, start, stop in scopes:
            replace(
                path,
                start,
                f'    let phase_{label}={tcx}.prof.generic_activity("phase_{label}");\n'
                + start,
            )
            replace(path, stop, f"    drop(phase_{label});\n" + stop)


def union(spans):
    end = total = 0
    for start, stop in sorted(spans):
        total += max(0, stop - max(end, start))
        end = max(stop, end)
    return total


def analyze(events):
    by = defaultdict(list)
    threads = defaultdict(lambda: defaultdict(list))
    for name, start, duration, thread in events:
        check(duration >= 0, (name, duration))
        by[name].append((start, start + duration))
        threads[name][thread].append((start, start + duration))
    times = {k: union(v) for k, v in by.items()}
    for name in (
        "mir_borrowck",
        "typeck_root",
        "phase_mir_types",
        "phase_visit",
        "phase_nll",
        "phase_propagation",
    ):
        check(times[name] > 0, name)
    for parent, children in [
        ("mir_borrowck", [s[0] for s in SCOPES["lib.rs"]]),
        ("phase_mir_types", [s[0] for s in SCOPES["type_check/mod.rs"]]),
        ("phase_nll", ["scc", "propagation"]),
    ]:
        for child in children:
            # crox truncates timestamps and durations to microseconds.
            key = "phase_" + child
            check(threads[key], key)
            for tid, intervals in threads[key].items():
                outer = sorted(threads[parent][tid])
                pos = 0
                latest = None
                for a, b in sorted(intervals):
                    while pos < len(outer) and outer[pos][0] <= a + 1:
                        latest = (
                            outer[pos][1]
                            if latest is None
                            else max(latest, outer[pos][1])
                        )
                        pos += 1
                    check(
                        latest is not None and latest >= b - 1,
                        (parent, child, tid, a, b),
                    )
    return dict(
        union_us=times,
        counts={k: len(v) for k, v in by.items()},
        fraction=times["phase_mir_types"] / times["mir_borrowck"],
    )


def measure(root, stock, name, group, detail=None):
    work = root / "worker"
    folder = root / f"{name}-{group}"
    folder.mkdir()
    d = stock / (PACKAGES[name] + "-stock")
    (line,) = [
        line.split("`")[1]
        for line in (d / "cargo.stderr").read_text().splitlines()
        if f" --crate-name {name} " in line
    ]
    tag, rustc, *args = shlex.split(line)
    check(
        Path(rustc) == control.RUSTC
        and Path(tag) == d / "tag"
        and args[:2] == ["--crate-name", name],
        name,
    )
    args = [x for x in args if not x.startswith("-Zself-profile")]
    args[args.index("--out-dir") + 1] = str(folder)
    env = options(work, folder, "cpu")
    if name == "serde_core":
        (out,) = (d / "target/release/build").glob("serde_core-*/out")
        env["OUT_DIR"] = str(out)
    exe = control.RUSTC if group < 0 else work / "rustc"
    cmd = [str(exe), "--sysroot", str(control.SYSROOT), *args]
    if group >= 0 and not detail:
        cmd.extend([f"-Zself-profile={folder}", "-Zself-profile-events=default"])
    save(folder / "command.json", dict(argv=cmd, cwd=str(d / "workspace")))
    p = subprocess.run(
        cmd, cwd=d / "workspace", env=env, capture_output=True, timeout=90
    )
    (folder / "stderr.txt").write_bytes(p.stderr)
    check(p.returncode == 0, (name, p.stderr[-500:]))
    artifacts = {
        f.name: digest(f) for f in folder.iterdir() if f.suffix in (".rlib", ".rmeta")
    }
    check(len(artifacts) == 2, artifacts)
    if group < 0:
        return artifacts
    (row,) = logs(folder, "cpu", dict(groups=0))
    check(row["name"] == name, row)
    if detail:
        stats = detail.read(folder, row)
        print(name, group, stats["ns"], flush=True)
        return dict(group=group, name=name, artifacts=artifacts, row=row, **stats)
    (profile,) = folder.glob("*.mm_profdata")
    unit, pid = profile.stem.rsplit("-", 1)
    check(unit == name and int(pid) == row["pid"], profile)
    crox = BASE / "runs/measureme/target/release/crox"
    subprocess.run(
        [crox, "--dir", folder, "--minimum-duration", "0"],
        cwd=folder,
        check=True,
        timeout=90,
    )
    events = [
        [e["name"], e["ts"], e["dur"], e["tid"]]
        for e in json.loads((folder / "chrome_profiler.json").read_text())
        if e["ph"] == "X"
        and e["pid"] == row["pid"]
        and (
            e["name"].startswith("phase_")
            or e["name"] in ("mir_borrowck", "typeck_root")
        )
    ]
    save(folder / "intervals.json", events)
    stats = analyze(events)
    check(stats["counts"]["phase_mir_types"] == row["solves"], stats["counts"])
    print(name, group, stats["union_us"], flush=True)
    return dict(
        group=group,
        name=name,
        artifacts=artifacts,
        profile=digest(profile),
        row=row,
        **stats,
    )


def main():
    detail = None
    if len(sys.argv) > 2:
        check(sys.argv[2:] == ["visitor"], sys.argv)
        import visitor as detail
    os.sched_setaffinity(0, POOL)
    check(
        os.sched_getaffinity(0) == POOL
        and not any(k.startswith("LIVE_") for k in os.environ),
        "environment",
    )
    stock = Path(sys.argv[1]).resolve(strict=True)
    check(
        stock.parent == BASE / "runs" and stock.name.startswith("stock-critical-"),
        stock,
    )
    root = Path(
        tempfile.mkdtemp(
            dir=BASE / "runs", prefix="visitor-" if detail else "borrow-phases-"
        )
    )
    print(root, flush=True)
    identity = control.preflight()
    save(root / "identity.json", identity)
    ref = json.loads((stock / "identity.json").read_text())
    for key in ("revision", "rustc_sha256", "sysroot_sha256", "corpus_sha256"):
        check(ref[key] == identity[key], key)
    worker = root / "worker"
    worker.mkdir()
    build(worker, detail.instrument if detail else instrument)
    names = list(CORE)
    expected = {n: measure(root, stock, n, -1) for n in names}
    trials = []
    for group in range(3):
        for n in names[group:] + names[:group]:
            t = measure(root, stock, n, group, detail)
            check(t["artifacts"] == expected[n], (n, group))
            trials.append(t)
    ratios = {
        n: statistics.median(t["fraction"] for t in trials if t["name"] == n)
        for n in names
    }
    print(ratios, root)
    save(
        root / "results.json",
        dict(
            ratios=ratios,
            trials=trials,
            expected=expected,
            driver=digest(worker / "rustc"),
        ),
    )


if __name__ == "__main__":
    main()
