"""Remove only selected compiler work from the observed Cargo schedule."""
import calendar
from datetime import datetime
import json
import re
import shutil
import subprocess
import time

import graph
from graph import baseline, control, corpus, PACKAGE, SELECTED, require
import report


def cargo_epoch_ns(html, launch_ns, wall_ns):
    """Cargo units are relative to its own UTC build start after process launch."""
    match, = re.findall(
        r"<td>Build start:</td><td>(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?Z</td>",
        html)
    stamp, fraction = match
    utc = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S")
    ns = calendar.timegm(utc.timetuple()) * 1_000_000_000 + int(fraction.ljust(9, "0"))
    require(launch_ns <= ns <= launch_ns + wall_ns, "Cargo epoch outside launched process")
    return ns


def ceiling(units, data, epoch, wall):
    names = {r["pid"]: r["args"]["name"] for r in data if r["name"] == "process_name"}
    active = {pid for pid, name in names.items() if name in SELECTED}
    require(sorted(names[p] for p in active) == sorted(SELECTED), names)
    # Keep process metadata for schedule matching and every dependency edge.
    filtered = [r for r in data if r["ph"] != "X" or r["pid"] in active]
    for pid in active:
        unit, = [u for u in units if u["name"].replace("-", "_") == names[pid]]
        emits = [r for r in filtered if r["name"] == "LLVM_module_codegen_emit_obj"
                 and r["pid"] == pid and r["ph"] == "X"]
        lo = epoch + unit["start"] * 1e6
        hi = lo + unit["duration"] * 1e6
        # Cargo rounds each of start and duration to a centisecond.
        require(emits and all(r["ts"] <= hi + 10000 and r["ts"] + r["dur"] >= lo - 10000
                              for r in emits), f"misaligned compiler trace for {names[pid]}")
    stages = report.schedule(units, filtered, epoch)
    keys = {u["i"] for u in units if u["name"].replace("-", "_") in SELECTED}
    require(len(keys) == 2, "wrong Cargo units")
    before = report.replay(units, lambda *_: 0)
    after = report.replay(units, lambda u, limit: limit if u["i"] in keys else 0)
    full = round((before - after) * 1e6)
    require(0 <= stages <= full < wall, (stages, full, wall))
    return dict(pids=names, wall_us=wall, eligible=sorted(report.ELIGIBLE),
                stages_us=stages, selected_units_us=full, cargo_units=units,
                stages_speedup=wall/(wall-stages), units_speedup=wall/(wall-full),
                suite_if_others_equal=(wall/(wall-full))**(1/len(corpus.cases())))


def profile(root, mode):
    folder = root / f"profile-{mode}"
    work, target = graph.workspace(folder)
    env = graph.env(target, mode)
    env["RUSTFLAGS"] = f"-Zself-profile={folder} -Zself-profile-events=default"
    command = corpus.build_command(PACKAGE, "release") + ["--timings"]
    started = time.time_ns()
    run = baseline.invoke(command, work, env, folder / "cargo")
    graph.inspect(folder / "cargo", target, mode)
    shutil.copyfile(target / "cargo-timings/cargo-timing.html", folder / "timing.html")
    html = (folder / "timing.html").read_text()
    cargo_start = cargo_epoch_ns(html, started, run["wall_ns"])
    raw = html.split("const UNIT_DATA = ", 1)[1]
    units, _ = json.JSONDecoder().raw_decode(raw)
    measureme = control.ROOT / "runs/measureme"
    require(control.output("git", "rev-parse", "HEAD", cwd=measureme)
            == "d3d4cac8b18d53b55e6d5425371a4422c9d83c86"
            and not control.output("git", "status", "--porcelain", cwd=measureme),
            "measureme revision")
    subprocess.run([measureme / "target/release/crox", "--dir", folder,
                    "--minimum-duration", "1"], cwd=folder, check=True)
    events = folder / "chrome_profiler.json"
    data = json.loads(events.read_text())
    return dict(ceiling(units, data, cargo_start//1000, run["wall_ns"]//1000),
                start_ns=started, cargo_start_ns=cargo_start,
                flags=env["RUSTFLAGS"], sha256=graph.sha(events.read_bytes()))
