"""Fresh GX10 diagnostics. None of these builds enter the latency population."""

from contextlib import nullcontext
import json
import subprocess
import time

from schedule_model import HERE, SELECTED, confirm, estimate, reduce, require
from confirm import CLIENT, PACKAGE, Service, baseline, control, corpus, graph, save
from selected_model import cargo_epoch_ns
import tracing


def reject(label, expected, operation):
    try:
        operation()
    except RuntimeError as err:
        require(expected in str(err), f"{label} failed unexpectedly: {err}")
        return str(err)
    raise RuntimeError(f"accepted invalid {label}")


def bind(folder, units, data, rustc):
    """Match the actual exec PID, even for simultaneous build_script_build invocations."""
    artifacts = [m for m in map(json.loads, (folder/"cargo.jsonl").read_text().splitlines())
                 if m["reason"] == "compiler-artifact"]
    require(artifacts and not any(m["fresh"] for m in artifacts), "empty or cached artifacts")
    launches = {}
    for file in (folder/"pids").iterdir():
        compiler, name, version, crate = file.read_text().splitlines()
        key = name, version, crate
        require(compiler == rustc and key not in launches, f"wrong compiler or duplicate {key}")
        launches[key] = int(file.name)
    linked = {r["pid"] for r in data if r["ph"] == "X" and r["name"] == "link_binary"}
    require(linked == set(launches.values()), f"wrong compiler invocations {linked}, {launches}")
    for u in units:
        script = "build-script" in u["target"]
        crate = "build_script_build" if script else u["name"].replace("-", "_")
        artifact, = [a for a in artifacts if a["target"]["name"].replace("-", "_") == crate
                     and (a["package_id"].endswith(f"#{u['name']}@{u['version']}")
                          or a["package_id"].endswith(f"/{u['name']}#{u['version']}"))]
        require(sorted(u["features"]) == sorted(artifact["features"]), "feature discrepancy")
        kind, = artifact["target"]["kind"]
        script_run = "(run)" in u["target"]
        u.update(package_id=artifact["package_id"], crate=crate, profile=artifact["profile"],
                 source=artifact["target"]["src_path"], kind="run" if script_run else kind)
        if not script_run:
            u["pid"] = launches.pop((u["name"], u["version"], crate))
    require(not launches, f"unaccounted rustc processes {launches}")


def profile(root, name, gpu=False):
    mode = "gpu" if gpu else "stock"
    folder = root/f"{name}-{mode}"
    print(folder, flush=True)
    work, target = graph.workspace(folder)
    env = graph.env(target, mode, CLIENT)
    (folder/"pids").mkdir()
    # The wrapper records only PID and package identity. exec preserves PID for crox.
    wrapper = folder/"tag"
    wrapper.write_text("""#!/bin/sh
set -eu
if [ "$2" = "--crate-name" ] && [ -n "${CARGO_PKG_NAME:-}" ]; then
    printf '%s\\n' "$1" "$CARGO_PKG_NAME" "$CARGO_PKG_VERSION" "$3" > "$TAG_DIR/$$"
fi
exec "$@"
""")
    wrapper.chmod(0o700)
    env.update(RUSTC_WRAPPER=str(wrapper), TAG_DIR=str(folder/"pids"),
               RUSTFLAGS=f"-Zself-profile={folder} -Zself-profile-events=default")
    cmd = corpus.build_command(name, "release") + ["--timings", "--verbose"]
    with Service(folder/"daemon", trace=True, warm=True) if gpu else nullcontext() as service:
        if gpu:
            env.update(service.env)
        mono = time.monotonic_ns()
        started = time.time_ns()
        row = baseline.invoke(cmd, work, env, folder/"cargo")
        drift = time.time_ns()-started - (time.monotonic_ns()-mono)
        require(abs(drift) < 1_000_000, "unstable UTC clock")
    corpus.check_output(target/"release"/name, *corpus.cases()[name])
    wall = row["wall_ns"]
    html = (target/"cargo-timings/cargo-timing.html").read_text()
    cargo_start = cargo_epoch_ns(html, started, wall)
    units, _ = json.JSONDecoder().raw_decode(html.split("const UNIT_DATA = ", 1)[1])
    subprocess.run([control.ROOT/"runs/measureme/target/release/crox", "--dir", folder,
                    "--minimum-duration", "1"], cwd=folder, check=True)
    data = json.loads((folder/"chrome_profiler.json").read_text())
    bind(folder, units, data, env["RUSTC"])
    worker = None
    if gpu:
        row.update(graph.inspect(folder/"cargo", target, mode, probes=folder))
        row.update(start_us=mono//1000, end_us=(mono+wall)//1000)
        confirm.verify_service(row, service.rows(), (folder/"cargo.stderr").read_text())
        worker = dict(zip(SELECTED, row["physical"], strict=True))
        row.update(trace=tracing.inspect(service, wall), service=service.stats)
    selected = SELECTED if name == PACKAGE else ()
    launch = (cargo_start-started)//1000
    result = reduce(units, data, cargo_start//1000, wall//1000, launch, selected,
                    worker=worker, origin=mono//1000+launch)
    if gpu:
        shifted = {key: dict(value) for key, value in worker.items()}
        for field in ("sent", "accepted", "received", "begin", "complete", "finish"):
            shifted[SELECTED[0]][field] += wall // 1000
        result["mutations"] = dict(missing_dispatch=reject(
            "physical request count", "physical request mismatch",
            lambda: confirm.verify_service(row, service.rows()[:1], (folder/"cargo.stderr").read_text())),
            shifted_worker=reject("shifted dispatch", "physical request outside",
                lambda: reduce([u.copy() for u in units], data, cargo_start//1000, wall//1000,
                               launch, selected, worker=shifted, origin=mono//1000+launch)))
    elif selected:
        result["mutations"] = dict(shifted_clock=reject(
            "shifted epoch", "misaligned",
            lambda: reduce([u.copy() for u in units], data, cargo_start//1000 + wall//1000,
                           wall//1000, launch, selected)))
    result.update(profile=row, flags=env["RUSTFLAGS"], start_ns=started, monotonic_ns=mono,
                  cargo_start_ns=cargo_start, clock_drift_ns=drift)
    save(folder/"timeline.json", result)
    result["trace_sha256"] = control.tree_digest(folder, ["."])
    return result


def collect(root):
    measureme = control.ROOT/"runs/measureme"
    require(control.output("git", "rev-parse", "HEAD", cwd=measureme)
            == "d3d4cac8b18d53b55e6d5425371a4422c9d83c86"
            and not control.output("git", "status", "--porcelain", cwd=measureme),
            "measureme revision")
    profiles = estimate({name: profile(root, name) for name in corpus.cases()})
    save(root/"stock.json", profiles)
    print("simulated", profiles["simulated_suite"], profiles["ranked"][0], flush=True)
    save(root/"physical.json", profile(root, PACKAGE, gpu=True))
