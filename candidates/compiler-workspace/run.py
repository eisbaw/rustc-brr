"""One real Cargo dependency graph with a shared native lexer and eight executable targets."""

from contextlib import ExitStack
from pathlib import Path
import json
import os
import random
import re
import runpy
from statistics import median
import subprocess
import sys
import time
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "compiler-program"))
p = SimpleNamespace(**runpy.run_path(str(HERE.parent / "compiler-program/run.py")))
from inputs import STOCK, FORK, control, write, require
import resident
import driver
import timeline

cargo = p.cargo
clock = time.monotonic_ns
names = ["compiler"] + ["compiler" + str(i) for i in range(1, 8)]
consumers = set(names)
units = {"rustc_lexer", "unicode_xid", "bench_input"} | consumers
native = ("cpu", "serial", "gpu")
modes = ("stock", "disabled", *native)
digest = p.wrapper.digest


def setup():
    root, report = p.setup()
    project = root / "path/workspace"
    lib, leaf = cargo.stock_graph.journey.prepare(root / "path")
    manifest = project / "compiler/Cargo.toml"
    original = leaf.read_text()
    point = "value + u64::"
    require(original.count(point) == 1, leaf)
    with manifest.open("a") as f:
        for i, name in enumerate(names):
            src = leaf.with_name(f"consumer{i}.rs") if i else leaf
            if i:
                src.write_text(original.replace(point, f"value + {i * 10} + u64::"))
            f.write(f'\n[[bin]]\nname = "{name}"\npath = "src/{src.name}"\n')
    report["config"].update(lib=lib, project=project)
    report.update(
        command=[*cargo.BUILD, "--keep-going"],
        manifest=digest(manifest),
        affinity=sorted(os.sched_getaffinity(0)),
    )
    write(root / "config.json", report)
    return root, report, leaf


def bound(folder, server, prior, row, names_sent, private):
    calls = server.rows()[prior:]
    require(
        len(calls) == (0 if private else len(names_sent)),
        (folder, len(calls), names_sent),
    )
    by = {r["nonce"]: r for r in calls}
    require(len(by) == len(calls), folder)
    details = row["programs"] = {}
    for name in names_sent:
        path = folder / name
        log = (path / "program.err").read_text()
        if private:
            require(
                "E0603" in log
                and "function `tokenize` is private" in log
                and "GPU resident nonce=" not in log
                and "GPU receipt " not in log
                and not (path / "program.json").exists(),
                name,
            )
            details[name] = dict(failed=True)
            continue
        (nonce,) = re.findall(r"^GPU resident nonce=(\d+)", log, re.M)
        hit = by.pop(int(nonce))
        require(hit["flags"] == 248 and hit["ok"] == 1, hit)
        if name in row["failed"]:
            require(
                "wrong whole crate response" in log
                and "GPU receipt " not in log
                and not (path / "program.json").exists(),
                name,
            )
            details[name] = dict(physical=hit, failed=True)
            continue
        receipts = [
            resident.fields(x[4:])
            for x in log.splitlines()
            if x.startswith("GPU receipt ")
        ]
        resident.verify([hit], log, receipts, expected_flags=248)
        q = p.read(path / "program.json")
        require(
            q["archive"] == row["archive"]
            and receipts[0]["crate"] == name
            and int(receipts[0]["pid"]) == q["pid"],
            q,
        )
        require(
            row["dispatch"][name] == q["begin_ns"] <= q["start_ns"]
            and q["start_ns"] // 1000
            <= hit["sent"]
            <= hit["complete"]
            <= q["end_ns"] // 1000,
            hit,
        )
        details[name] = dict(physical=hit, **q)
    require(not by, folder)
    for k in ("request", "object"):
        require(len({c[k] for c in calls}) == len(calls), (folder, k))
    if len(calls) == 8:
        row["arrival_spread_us"] = max(x["sent"] for x in calls) - min(
            x["sent"] for x in calls
        )
        row["server_span_us"] = max(x["complete"] for x in calls) - min(
            x["begin"] for x in calls
        )
        row["host_dispatch_us"] = (
            max(row["dispatch"][k] for k in names)
            - min(row["dispatch"][k] for k in names)
        ) / 1000
        row["publication_to_dispatch_us"] = (
            min(row["dispatch"][k] for k in names) - row["receipt"]["published_ns"]
        ) / 1000


def invoke(
    root,
    report,
    mode,
    tag,
    state=None,
    *,
    target=None,
    changed=units,
    leaf=0,
    edited=False,
    negative=False,
    private=False,
    measure=False,
    cold=False,
):
    d = root / "attempts" / tag
    d.mkdir(parents=True)
    target = target or tag
    destination = root / "targets" / target
    out = destination / "release"
    prior = {n: digest(out / n) for n in names if private and (out / n).exists()}
    require(destination.exists() == (target != tag), destination)
    env = cargo.delivery.build_env(destination)
    start_cost = 0
    if mode == "disabled":
        env.update(RUSTC=str(FORK))
    if mode in native:
        settings, srv, stats = state
        before = len(srv.rows())
        previous = sum(
            l.startswith("library ") for l in srv.log.read_text().splitlines()
        )
        if cold:
            start_cost = stats["startup_ns"]
    command = report["command"]
    project = report["config"]["project"]
    start = clock()
    if state:
        srv.check_identity()
        write(d / "target.json", str(destination))
        env.update(settings, DELIVERY_ATTEMPT=str(d))
    launch = clock()
    proc = subprocess.run(
        command, cwd=project, env=env, capture_output=True, timeout=100
    )
    end = clock()
    (d / "cargo.err").write_bytes(proc.stderr)
    (d / "cargo.out").write_bytes(proc.stdout)
    require(
        (proc.returncode != 0) == (negative or private),
        (tag, proc.stderr[-1800:], proc.stdout[-600:]),
    )
    events = [json.loads(line) for line in proc.stdout.splitlines()]
    built = [
        e["target"]["name"].replace("-", "_")
        for e in events
        if e["reason"] == "compiler-artifact" and not e["fresh"]
    ]
    failed = changed - set(built)
    if private:
        errors = proc.stderr.decode()
        require(
            failed == consumers
            and errors.count("error[E0603]: function `tokenize` is private")
            == len(names)
            and sorted(
                re.findall(r'could not compile `compiler` \(bin "([^"]+)"\)', errors)
            )
            == names,
            (tag, failed, errors[-1200:]),
        )
    elif negative:
        require(
            len(failed) == 2
            and failed <= consumers
            and b"wrong whole crate response" in proc.stdout + proc.stderr,
            (failed, proc.stderr[-900:]),
        )
    else:
        require(not failed, (tag, failed))
    require(
        len(built) == len(set(built)) and set(built) == changed - failed,
        (tag, built, changed),
    )
    sent = {f.stem: p.read(f)["begin_ns"] for f in d.glob("*.dispatch")}
    require(set(sent) == (changed if state else set()), (d, sent, changed))
    for k in sent:
        cargo.check_dispatch(d / (k + ".dispatch"))
    (archive,) = (out / "deps").glob("librustc_lexer-*.rlib")
    row = dict(
        mode=mode,
        tag=tag,
        target=target,
        exit=proc.returncode,
        start_ns=start,
        cargo_ns=end - launch,
        end_ns=end,
        total_ns=end - start + start_cost,
        startup_ns=start_cost,
        rebuilt=built,
        failed=sorted(failed),
        dispatch=sent,
        archive=digest(archive),
        metadata=digest(archive.with_suffix(".rmeta")),
        products={},
    )
    if state:
        hits = [
            resident.fields(l)
            for l in srv.log.read_text().splitlines()
            if l.startswith("library ")
        ][previous:]
        require(len(hits) == int("rustc_lexer" in sent), hits)
        if hits:
            artifacts = [
                e["target"]["name"]
                for e in events
                if e["reason"] == "compiler-artifact"
            ]
            require(
                all(
                    artifacts.index(dep) < artifacts.index("rustc_lexer")
                    for dep in ("bench_input", "unicode_xid")
                ),
                (tag, artifacts),
            )
            row["eligible_after_lexer"] = len(names)
            hit = row["library"] = hits[0]
            r = row["receipt"] = p.read(d / "receipt.json")
            require(
                hit["tag"] == tag
                and hit["status"] == "0"
                and hit["typed"] == "1"
                and int(hit["nonce"]) == r["library_nonce"]
                and row["archive"] == r["archive"]
                and row["metadata"] == r["metadata"]
                and digest(d / "native.o") == r["object"]
                and digest(d / "input.qin") == r["packet"],
                tag,
            )
            require(r["published_ns"] <= min(sent[n] for n in names), tag)
            if tag.startswith("edit-"):
                code = d / "code.bin"
                subprocess.run(
                    [
                        "objcopy",
                        "-O",
                        "binary",
                        "--only-section=.text",
                        d / "native.o",
                        code,
                    ],
                    check=True,
                )
                require(code.stat().st_size > 0, tag)
                row["text"] = digest(code)
        for name in consumers & changed:
            command = p.read(d / (name + ".dispatch"))["command"]
            require(
                [v for v in command if v.startswith("rustc_lexer=")]
                == ["rustc_lexer=" + str(archive)],
                name,
            )
        bound(d, srv, before, row, changed & consumers, private)
        calls = [c for c in stats["consumers"] if c["folder"] == tag]
        require(
            len(calls) == len(row["programs"]) == len({c["pid"] for c in calls}), tag
        )
        for call in calls:
            program = row["programs"][call["name"]]
            require(
                call["ok"] == (call["name"] not in failed)
                and call["pid"] == stats["program_pids"][call["slot"]]
                and (not call["ok"] or call["pid"] == program["pid"]),
                call,
            )
    for i, name in enumerate(names):
        exe = out / name
        if name in failed:
            require(not exe.exists() or digest(exe) == prior.get(name), exe)
            continue
        product = row["products"][name] = {}
        bias = i * 10 + (0 if i else leaf)
        cargo.check_binary(d, exe, product, bias, edited, False, False)
        if measure:
            affinity = os.sched_getaffinity(0)
            try:
                os.sched_setaffinity(0, {6})
                product.update(cargo.stock_graph.quality(exe, bias=bias))
            finally:
                os.sched_setaffinity(0, affinity)
    require(
        len({v["binary"] for v in row["products"].values()}) == 8 - len(failed), tag
    )
    write(d / "sample.json", row)
    print(tag, len(built), round(row["total_ns"] / 1e6, 2), "ms", flush=True)
    return row


def compare(rows):
    for name in names:
        require(
            all(
                r["products"][name]["output"]
                == rows["stock"]["products"][name]["output"]
                for r in rows.values()
            ),
            name,
        )
        require(len({rows[k]["products"][name]["binary"] for k in native}) == 1, name)
        for field in ("object", "request"):
            require(
                len({rows[k]["programs"][name]["physical"][field] for k in native})
                == 1,
                name,
            )
    require(len({rows[k]["archive"] for k in native}) == 1, "crossed archive")


def screen(root, report, pools=None):
    phase = "steady" if pools else "cold"
    groups = report[phase] = []
    rng = random.Random(131 + int(bool(pools)))
    for i in range(4):
        rows = {}
        for m in rng.sample(modes, len(modes)):
            tag = f"{phase}-{i}-{m}"
            with ExitStack() as stack:
                state = None
                if m in native:
                    state = (
                        pools[m]
                        if pools
                        else stack.enter_context(
                            driver.session(root, report, p, tag, m, names)
                        )
                    )
                rows[m] = invoke(
                    root, report, m, tag, state, cold=not pools, measure=i > 0
                )
        compare(rows)
        groups.append(rows)
        write(root / "progress.json", report)
    result = report[phase + "_medians"] = {}
    for m in modes:
        result[m] = dict(
            total_ms=median(g[m]["total_ns"] for g in groups[1:]) / 1e6,
            speedup_vs_gpu=median(
                g[m]["total_ns"] / g["gpu"]["total_ns"] for g in groups[1:]
            ),
            runtime_ratio={
                name: median(
                    g[m]["products"][name]["runtime_median_ns"]
                    / g["stock"]["products"][name]["runtime_median_ns"]
                    for g in groups[1:]
                )
                for name in names
            },
        )
        print(phase, m, result[m]["total_ms"], result[m]["speedup_vs_gpu"])


def main():
    root, report, leaf = setup()
    for i in range(3):
        for m in ("gpu", "serial") if i % 2 == 0 else ("serial", "gpu"):
            tag = f"profile-{i}-{m}"
            with driver.session(root, report, p, tag, m, names, trace=True) as state:
                row = invoke(root, report, m, tag, state)
            report[tag] = timeline.trace(state[1], row)
            write(root / "progress.json", report)
    import edits

    with ExitStack() as stack:
        pools = {
            m: stack.enter_context(
                driver.session(root, report, p, "persistent-" + m, m, names)
            )
            for m in native
        }
        edits.journey(root, report, leaf, pools, sys.modules[__name__])
        screen(root, report, pools)
    edits.crossed(root, report, sys.modules[__name__])
    screen(root, report)
    info = p.read(root / "identity.json")
    require(all(v == info[k] for k, v in control.inputs().items()), "inputs changed")
    write(root / "results.json", report)


if __name__ == "__main__":
    main()
