"""Change only the LRM1 cleanup policy under one Cargo target per schedule."""

import argparse
from collections import Counter
from contextlib import ExitStack
import json
from pathlib import Path
import runpy
import socket
import subprocess
import traceback

HERE = Path(__file__).resolve().parent
original = runpy.run_path(str(HERE.parent / "lexer-original-cargo/run.py"))
replay, cargo = original["replay"], original["cargo"]
dispatch = replay["native"]["dispatch"]
build = original["journey"].build
require, write, sha = original["require"], original["write"], original["sha"]
Reader = runpy.run_path(str(HERE.parent / "lexer-runtime-mir/reader.py"))["Reader"]
KEY = "RUSTC_GPU_INLINE_MIR"


def read(path):
    return json.loads(path.read_text())


def packet(folder, direct):
    mir = Reader((folder / "native.o").read_bytes())
    code = [op for body in mir.bodies.values() for op in body.code.values()]
    counts = Counter(op.op for op in code)
    require(len(mir.bodies) == 35 and counts[21] == 1, folder)
    require(
        (counts[12], counts[17], counts[22])
        == ((0, 0, 130) if direct else (130, 26, 0)),
        (folder, counts),
    )
    require(all(not op.unwind for op in code if op.op == 22), folder)
    return dict(counts)


def dep_info(target, direct, worker, folder):
    (dep,) = (target / "release/deps").glob("rustc_lexer-*.d")
    (folder / "lexer.d").write_bytes(dep.read_bytes())
    lines = dep.read_text().splitlines()
    prefix = f"# env-dep:{KEY}"
    selector = prefix + ("=1" if direct else "")
    require([v for v in lines if v.startswith(prefix)] == [selector], dep)
    require(f"# env-dep:LPB_WORKER={worker}" in lines and f"{worker}:" in lines, dep)
    return dict(
        selector=selector,
        other=sha("\n".join(s for s in lines if s != selector).encode()),
    )


def stale_client(root, folder, direct, driver, worker):
    """Use the actual Cargo client with a stale config or a stale environment."""
    data = read(folder / "rustc_lexer.dispatch")
    cfg = read(folder / "config.json")
    before = len(driver["requests"]), len(worker["requests"])
    refused = []
    for fault in ("policy", "absent", "environment"):
        d = root / "attempts" / (folder.name + "-stale-" + fault)
        out = d / "out"
        out.mkdir(parents=True)
        request = cfg.copy()
        selected = direct
        if fault == "environment":
            selected = not direct
        elif fault == "policy":
            request["inline_mir"] = selected = not direct
        else:
            del request["inline_mir"]
            selected = False
        write(d / "config.json", request)
        env = cargo.delivery.build_env(d / "target")
        env.update(ITERATOR_SOCKET=cfg["driver"], DELIVERY_ATTEMPT=str(d))
        if selected:
            env[KEY] = "1"
        cmd = data["command"].copy()
        cmd[cmd.index("--out-dir") + 1] = str(out)
        p = subprocess.run(
            [root / "client", *cmd],
            cwd=data["cwd"],
            env=env,
            capture_output=True,
            timeout=30,
        )
        (d / "client.err").write_bytes(p.stderr)
        require(p.returncode == 1 and b"stale LRM1 publisher policy" in p.stderr, d)
        require(
            (d / "rustc_lexer.dispatch").is_file()
            and not (d / "receipt.json").exists()
            and not (d / "stage").exists()
            and not any(out.iterdir()),
            d,
        )
        require((len(driver["requests"]), len(worker["requests"])) == before, d)
        refused.append(fault)
    return refused


def stale_worker(folder, direct):
    cfg = read(folder / "config.json")
    nonce = cfg["policy"] + ("@cleanup" if direct else "@direct")
    output = folder / "wrong-policy.o"
    payload = [
        nonce,
        str(folder / "input.qin"),
        str(output),
        list(map(str, cfg["xid"])),
    ]
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(30)
        s.connect(cfg["socket"])
        s.sendall(json.dumps(payload).encode() + b"\n")
        with s.makefile("rb") as stream:
            response = json.loads(stream.readline())
    require(
        response == {"error": 435, "reason": "LRM1 worker policy mismatch"}
        and not output.exists(),
        folder,
    )
    return nonce


def check_dispatch(folder, state, row, direct):
    cfg = read(folder / "config.json")
    receipt = row["receipt"]
    driver = state["driver"]
    policy, device = row["mode"].split("-")
    worker = state["sessions"][device]
    request = worker["requests"][-1]
    require(worker["inline_mir"] is cfg["inline_mir"] is direct, folder)
    expected = policy + ("@direct" if direct else "@cleanup")
    require(
        request["nonce"] == receipt["worker_policy"] == expected
        and request["image"] == str(folder / "input.qin")
        and request["output"] == str(folder / "native.o")
        and request["response"] == receipt["worker"],
        folder,
    )
    require(
        driver["requests"][-1]
        == dict(folder=folder.name, ticket=receipt["ticket"], ok=not row["exit"]),
        folder,
    )
    for key, pid in driver["processes"][row["mode"]].items():
        require(receipt[key]["pid"] == pid, (folder, key))
    require(receipt["encode"]["extra"].get(KEY) == ("1" if direct else None), folder)


def exercise(root, config, report, mode):
    policy, device = mode.split("-")
    target = root / "targets" / mode
    require(not target.exists(), target)
    previous = None
    rows = report["trials"][mode] = {}
    for phase, direct in (
        ("initial", False),
        ("restart", False),
        ("direct", True),
        ("restore", False),
    ):
        tag = mode + "-" + phase
        logs = root / "services" / tag
        logs.mkdir(parents=True)
        state = report["pools"][tag] = dict(tools=report["tools"], sessions={})
        cfg = dict(config, inline_mir=direct)
        with ExitStack() as stack:
            path = stack.enter_context(
                cargo.delivery.session(
                    root, device, cfg["xid"], state["sessions"], inline_mir=direct
                )
            )
            shared = {device: path}
            params = dict(
                cfg,
                driver=stack.enter_context(
                    dispatch(root, cfg, shared, state, policies=[policy], logs=logs)
                ),
            )
            if phase == "restart":
                # Restart both services with the same policy. Neither PID
                # nor the new socket should invalidate the target.
                repeat = rows[phase] = build(
                    root,
                    cargo,
                    params,
                    mode,
                    tag,
                    shared=shared,
                    target=target,
                    changed=set(),
                )
                require(
                    not state["driver"]["requests"]
                    and not state["sessions"][device]["requests"]
                    and repeat["import"] == previous["import"]
                    and repeat["binary"] == previous["binary"],
                    tag,
                )
                continue
            row = rows[phase] = build(
                root,
                cargo,
                params,
                mode,
                tag,
                shared=shared,
                target=target,
                changed={"rustc_lexer", "compiler"} if previous else cargo.UNITS,
            )
            folder = root / "attempts" / tag
            check_dispatch(folder, state, row, direct)
            worker = state["sessions"][device]
            driver = state["driver"]
            row["opcodes"] = packet(folder, direct)
            row["deps"] = dep_info(target, direct, root / "shared" / device, folder)
            row["noop"] = build(
                root,
                cargo,
                params,
                mode,
                tag + "-noop",
                target=target,
                shared=shared,
                changed=set(),
            )
            for key in ("binary", "import", "output"):
                require(row["noop"][key] == row[key], (tag, key))
            require(
                len(worker["requests"]) == len(driver["requests"]) == 1
                and not (root / "attempts" / (tag + "-noop") / "receipt.json").exists(),
                tag,
            )
            row["client_rejected"] = stale_client(root, folder, direct, driver, worker)
            row["worker_rejected"] = stale_worker(folder, direct)
            require(
                len(worker["requests"]) == 2
                and worker["requests"][-1]["nonce"] == row["worker_rejected"],
                tag,
            )
            if previous:
                # The request, source and dependency identity are identical.
                # Only replace the worker response with the previous policy.
                old = root / "attempts" / previous["tag"] / "native.o"
                message = (
                    "LRM1 unexpected cleanup block"
                    if direct
                    else "LRM1 unknown opcode 22"
                )
                bad = row["crossed"] = build(
                    root,
                    cargo,
                    params,
                    mode,
                    tag + "-crossed",
                    shared=shared,
                    wrong=old,
                    changed={"unicode_xid", "bench_input"},
                    error=message,
                )
                failed = root / "attempts" / bad["tag"]
                check_dispatch(failed, state, bad, direct)
                require(
                    bad["receipt"]["packet"]
                    == row["receipt"]["packet"]
                    == previous["receipt"]["packet"],
                    tag,
                )
                require(
                    (failed / "native.o").read_bytes() == old.read_bytes()
                    and not any((failed / "stage").iterdir())
                    and bad["receipt"]["encode"]["code"] == 1,
                    tag,
                )
                require(
                    len(worker["requests"]) == 3 and len(driver["requests"]) == 2, tag
                )
                require(
                    previous["receipt"]["object"] != row["receipt"]["object"]
                    and previous["import"]["metadata"] != row["import"]["metadata"]
                    and previous["receipt"]["elf"] == row["receipt"]["elf"]
                    and previous["deps"]["other"] == row["deps"]["other"]
                    and previous["output"] == row["output"],
                    tag,
                )
            previous = row
        write(root / "progress.json", report)
    for key in ("binary", "import", "deps"):
        require(rows["initial"][key] == rows["restore"][key], (mode, key))
    require(
        rows["initial"]["receipt"]["object"] == rows["restore"]["receipt"]["object"],
        mode,
    )


def main(development):
    root, cfg, report = original["prepare"](development, candidate=HERE)
    lib, _ = cargo.stock_graph.journey.prepare(root / "path")
    cfg = dict(cfg, project=root / "path/workspace", lib=lib)
    report.update(
        trials={},
        failures={},
        inputs=cfg,
        workers=read(root / "identity.json")["workers"],
    )
    for policy in ("typed", "resolved"):
        for device in ("gpu", "cpu"):
            mode = policy + "-" + device
            try:
                exercise(root, cfg, report, mode)
            except Exception:
                report["failures"][mode] = traceback.format_exc()
                traceback.print_exc()
            write(root / "progress.json", report)
    if not development:
        require(replay["checkout"]() == report["checkout"], "checkout changed")
    if not report["failures"]:
        for policy in ("typed", "resolved"):
            for phase in ("initial", "direct", "restore"):
                gpu, cpu = (
                    report["trials"][policy + "-" + device][phase]
                    for device in ("gpu", "cpu")
                )
                for key in ("object", "packet", "elf"):
                    require(
                        gpu["receipt"][key] == cpu["receipt"][key], (policy, phase, key)
                    )
    write(root / "results.json", report)
    print(root / "results.json", flush=True)
    require(not report["failures"], list(report["failures"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", action="store_true")
    main(parser.parse_args().development)
