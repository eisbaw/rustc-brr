"""One real Cargo invocation, including native receipt and freshness checks."""

import json
from pathlib import Path
import subprocess
from workload import BINS, EDIT, COMMAND, DRIVER, source, ex, count_leaves, require, sha, graph


def verify_actions(actions, rows, expected, root, target, output, invalid, srv, driver):
    selected = [a for a in actions if a["kind"] == "selected"]
    require(
        sorted(a["crate"] for a in selected) == sorted(expected)
        and len(rows) == len(selected),
        actions,
    )
    pending = {r["request"]: r for r in rows}
    for action in selected:
        name = action["crate"]
        src = source(root, name).read_text()
        packet = ex.request(name, src)
        row = pending.pop(ex.graph.fingerprint(packet))
        require(
            row["flags"] == ex.MASK << 3
            and row["upload"] == len(packet)
            and row["magic"] == "36435253"
            and action["cwd"] == str(root / "project"),
            row,
        )
        hashed = Path(action["output"])
        public = target / "release" / name
        dep = Path(action["dep_info"])
        if invalid:
            require(
                not action["ok"]
                and row["elf"] == 16
                and not any(p.exists() for p in (public, hashed, dep)),
                action,
            )
            continue
        require(
            action["ok"]
            and action["nonce"] == row["nonce"]
            and action["bytes"] == row["elf"]
            and action["object"] == row["object"]
            and action["request"] == row["request"]
            and action["begin_us"]
            <= row["sent"]
            <= row["complete"]
            <= action["end_us"],
            action,
        )
        require(
            hashed.parent == target / "release/deps" and hashed.samefile(public), hashed
        )
        text = dep.read_text()
        require(
            all(
                s in text
                for s in (
                    str(driver),
                    str(srv.executable),
                    f"src/bin/{name}.rs",
                    "# env-dep:GPU_WHOLE_DIGEST=" + srv.digest,
                )
            ),
            text,
        )
        output[name]["dep_info"] = text
        output[name]["elf"] = ex.validate(row, name, src, public.read_bytes())
        require(output[name]["elf"]["reached"] == 1023, name)
    require(not pending, pending)


def build(
    root, mode, phase, srv=None, *, driver=DRIVER, reuse=None, expected=None, cold=False,
    charge_launch=False, model_count=None, timed_cargo=None,
):
    bins = BINS if model_count is None else graph(model_count)
    if expected is None:
        expected = bins
    require(set(expected) <= bins.keys(), "unregistered Cargo target")
    tag = phase + "-" + mode
    directory = root / "attempts" / tag
    actions = directory / "actions"
    actions.mkdir(parents=True)
    target = root / "targets" / (tag if reuse is None else reuse + "-" + mode)
    require(target.exists() == (reuse is not None), target)
    env = ex.check.env_for(directory)
    env.update(
        CARGO_TARGET_DIR=str(target),
        RUSTC=str(ex.check.RUSTC if mode == "disabled" else ex.control.RUSTC),
    )
    if srv:
        srv.check_identity()
        before = len(srv.rows())
        env.update(
            srv.env,
            RUSTC_WRAPPER=str(driver),
            GPU_ACTIONS=str(actions),
            GPU_SSA_MASK=str(ex.MASK),
        )
        if model_count is not None:
            env["GPU_MODEL_COUNT"] = str(model_count)
    memory = {
        k: int(v.split()[0])
        for k, v in (
            line.split(":", 1)
            for line in Path("/proc/meminfo").read_text().splitlines()
        )
        if k in {"MemAvailable", "SwapFree", "MemFree"}
    }
    start = ex.CLOCK()
    if timed_cargo:
        p, end = timed_cargo(directory, COMMAND, env, root / "project")
    else:
        p = subprocess.run(
            COMMAND, cwd=root / "project", env=env, capture_output=True, timeout=120
        )
        end = ex.CLOCK()
    (directory / "cargo.err").write_bytes(p.stderr)
    (directory / "cargo.out").write_bytes(p.stdout)
    invalid = phase == "invalid"
    require((p.returncode != 0) == invalid, (tag, p.stderr[-1500:]))
    events = [json.loads(line) for line in p.stdout.splitlines()]
    require(
        events[-1] == {"reason": "build-finished", "success": not invalid}, events[-1]
    )
    artifacts = [a for a in events if a["reason"] == "compiler-artifact"]
    changed = [a["target"]["name"] for a in artifacts if not a["fresh"]]
    require(sorted(changed) == ([] if invalid else sorted(expected)), (tag, changed))
    if invalid:
        require(
            (b"SRC6 diagnostic=" in p.stderr if srv else b"unknown_fn" in p.stderr)
            and all(a["target"]["name"] != EDIT for a in artifacts),
            tag,
        )
    elif not invalid:
        require(sorted(a["target"]["name"] for a in artifacts) == sorted(bins), tag)
    products, fresh = {}, {}
    if reuse is not None:
        previous = root / "attempts" / (reuse + "-" + mode) / "result.json"
        original = json.loads(previous.read_text())["products"]
    for event in artifacts:
        name = event["target"]["name"]
        exe = target / "release" / name
        require(
            event["executable"] == str(exe)
            and event["filenames"] == [str(exe)]
            and event["profile"]["opt_level"] == "3"
            and event["target"]["kind"] == ["bin"],
            event,
        )
        if event["fresh"]:
            fresh[name] = sha(exe.read_bytes())
            require(
                reuse is not None and original[name]["digest"] == fresh[name],
                ("stale fresh artifact", name),
            )
        if name in changed:
            raw = exe.read_bytes()
            idx = None if phase == "edited" and name == EDIT else bins[name]
            products[name] = dict(
                digest=sha(raw), size=len(raw), **ex.execute(exe, idx)
            )
            (directory / name).write_bytes(raw)
            if mode == "gpu" and phase == "cold":
                products[name]["panels"] = count_leaves(root, name, raw)
    logs = [json.loads(x.read_text()) for x in sorted(actions.glob("*.json"))]
    record = dict(
        tag=tag,
        memory_kib=memory,
        mode=mode,
        phase=phase,
        begin_ns=start,
        end_ns=end,
        wall_ns=end - start,
        startup_ns=srv.stats["startup_ns"] if srv and cold else 0,
        changed=changed,
        status=p.returncode,
        products=products,
        fresh=fresh,
    )
    if timed_cargo:
        times = json.loads((directory / "arrivals.json").read_text())
        record["artifacts_ns"] = {
            event["target"]["name"]: timestamp
            for event, timestamp in zip(events, times, strict=True)
            if event["reason"] == "compiler-artifact"
        }
    if srv:
        rows = srv.completed(before + len(expected))[before:]
        verify_actions(
            logs, rows, expected, root, target, products, invalid, srv, driver
        )
        record.update(
            requests=rows, probes=len([a for a in logs if a["kind"] == "probe"])
        )
        if rows:
            earliest = min(r["sent"] for r in rows)
            latest = max(r["finish"] for r in rows)
            record.update(
                prefix_us=earliest - start / 1000,
                span_us=latest - earliest,
                arrival_us=max(r["sent"] for r in rows) - earliest,
                tail_us=end / 1000 - latest,
            )
    record["total_ns"] = record["wall_ns"] + record["startup_ns"]
    if charge_launch:
        require(srv and not cold and srv.start <= start and before == 0, tag)
        record.update(launch_ns=srv.start, total_ns=end - srv.start)
    ex.write(directory / "result.json", record)
    print(
        tag, round(record["total_ns"] / 1e6, 3), "ms", len(changed), "built", flush=True
    )
    return record
