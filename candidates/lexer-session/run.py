"""Fresh release builds with a shared worker per device, alternating lexer session count."""

import argparse
from contextlib import ExitStack, contextmanager
from itertools import count
import os
from pathlib import Path
import random
import shutil
from statistics import median
import subprocess
import threading

from indexed import Indexed, replay, BASE
import queries

MODES = ("stock", "cpu-indexed", "cpu-session", "gpu-indexed", "gpu-session")
POOL = {5, 6, 7, 8, 15, 16, 17, 18}


def pressure():
    return dict(
        memory=Path("/proc/pressure/memory").read_text(),
        load=os.getloadavg(),
        free=[
            line
            for line in Path("/proc/meminfo").read_text().splitlines()
            if line.startswith(("MemAvailable:", "SwapFree:"))
        ],
    )


def observe(pid, stop, seen):
    children = Path(f"/proc/{pid}/task/{pid}/children")
    while not stop.wait(0.001):
        for child in children.read_text().split():
            try:
                for t in Path("/proc", child, "task").iterdir():
                    stat = (t / "stat").read_text().rsplit(")", 1)[1].split()
                    seen.setdefault(int(child), set()).add(int(stat[36]))
            except (ProcessLookupError, FileNotFoundError):
                continue


@contextmanager
def select(srv, fused, audit):
    if srv:
        if fused:
            srv.native_env["NATIVE_LEXER_SESSION"] = "1"
        if audit:
            srv.native_env["RUSTC_GPU_SESSION_AUDIT"] = "1"
    try:
        yield srv
    finally:
        if srv:
            srv.native_env.pop("NATIVE_LEXER_SESSION", None)
            srv.native_env.pop("RUSTC_GPU_SESSION_AUDIT", None)


def sample(exp, mode, label, width, srv, cold, audit=False, *, pool=POOL, fused=None, first=True):
    g = exp.g
    if fused is None:
        fused = mode.endswith("-session")
    seen = {}
    if srv:
        pid = srv.native_stats["server_pid"]
        for p in (pid, srv.pid):
            g.require(os.sched_getaffinity(p) == pool, (label, p))
    if audit and srv:
        stop = threading.Event()
        th = threading.Thread(target=observe, args=(pid, stop, seen))
        th.start()
    try:
        with select(srv, fused, audit):
            data = (exp.single if width == 1 else exp.concurrent)(
                mode.replace("-session", "-indexed"), label, srv, cold, first
            )
    finally:
        if audit and srv:
            stop.set()
            th.join()
    data.update(arm=mode, audit=audit)
    if srv:
        ids = set()
        for row in data["targets"]:
            g.require(row["compiler_sessions"] == (4 if fused else 5), row["tag"])
            folder = exp.root / "attempts" / row["tag"]
            rec = g.load(folder / "rustc_lexer.json")
            unit = row["units"][g.LEX]
            unit["product"] = {
                k: rec[k]
                for k in (
                    "source_sha256",
                    "packet",
                    "archive",
                    "metadata",
                    "object",
                    "elf",
                )
            }
            unit["worker_nonce"] = rec["library_nonce"]
            for u in row["units"].values():
                for v in u["starts"]:
                    g.require(
                        v["pid"] not in ids
                        and u["begin_ns"]
                        <= v["start_ns"]
                        < v["end_ns"]
                        <= u["published_ns"],
                        v,
                    )
                    ids.add(v["pid"])
            g.require(fused == ("lexer_exchange_ns" in row["host"]), label)
            if fused:
                g.require(
                    not (folder / "project.err").exists() and "project" not in rec,
                    label,
                )
        if audit:
            g.require(
                seen and seen.keys() == ids and set.union(*seen.values()) <= pool,
                (label, seen),
            )
            data["child_cores"] = {k: sorted(v) for k, v in seen.items()}
    return data


def screen(exp, width, cold, pilot):
    g, root, r = exp.g, exp.root, exp.report
    phase = f"w{width}-" + ("cold" if cold else "steady")
    rng = random.Random(1790 + width + int(cold))
    groups = r[phase] = []
    with ExitStack() as stack:
        # Keep a single CUDA context live in steady state. Both arms use
        # exactly the same server image and fresh per-crate processes.
        running = {}
        if not cold:
            for dev in ("cpu", "gpu"):
                running[dev] = stack.enter_context(
                    exp.worker(dev + "-indexed", phase + "-" + dev, width)
                )
        for i in range(2 if pilot else 4):
            group = {}
            for mode in rng.sample(MODES, len(MODES)):
                dev = mode.split("-")[0]
                label = f"{phase}-{i}-{mode}"
                before = pressure()
                with ExitStack() as one:
                    srv = (
                        one.enter_context(
                            exp.worker(
                                mode.replace("-session", "-indexed"), label, width
                            )
                        )
                        if cold
                        else running.get(dev)
                    )
                    trial = sample(
                        exp, mode, label, width, srv, cold, audit=not i and not cold
                    )
                trial.update(before=before, after=pressure())
                group[mode] = trial
            all_rows = [
                row
                for mode, s in group.items()
                if mode != "stock"
                for row in s["targets"]
            ]
            g.parity(all_rows)
            products = [t["units"][g.LEX]["product"] for t in all_rows]
            g.require(
                all(p == products[0] for p in products),
                ("lexer mismatch", products[:4]),
            )
            if not i and not cold:
                for dev in ("cpu", "gpu"):

                    def folders(kind):
                        return [
                            root / "attempts" / v["tag"]
                            for v in group[dev + "-" + kind]["targets"]
                        ]

                    r[f"audit-{width}-{dev}"] = [
                        queries.compare(a, b)
                        for a, b in zip(
                            folders("indexed"), folders("session"), strict=True
                        )
                    ]
            groups.append(group)
            g.write(root / f"{phase}-round-{i}.json", group)

    def wall(group, m):
        return group[m]["through_cargo_ns"] / 1e6

    summary = r[phase + "-summary"] = dict(
        medians_ms={m: median(wall(h, m) for h in groups[1:]) for m in MODES},
        paired_savings_ms={
            d: median(
                wall(h, d + "-indexed") - wall(h, d + "-session") for h in groups[1:]
            )
            for d in ("cpu", "gpu")
        },
        paired_ratios={
            m: median(wall(h, m) / wall(h, "gpu-session") for h in groups[1:])
            for m in ("stock", "cpu-session")
        },
    )
    print(phase, summary, flush=True)


def import_generic(g, root, row):
    target = root / "targets" / row["tag"]
    deps = target / "release/deps"
    (lib,) = deps.glob("librustc_lexer-*.rlib")
    exe = root / "attempts" / row["tag"] / "generic"
    cmd = [
        g.c.RUSTC,
        "--edition=2021",
        BASE / "lexer-wide/client.rs",
        "--extern",
        f"rustc_lexer={lib}",
        "-L",
        f"dependency={deps}",
        "-o",
        exe,
    ]
    subprocess.run(cmd, check=True)
    return g.c.output(exe)


def controls(exp, *, mode="gpu-indexed", reference="gpu-session", group="w1-steady"):
    import probes

    isolation, edits = replay["isolation"], replay["edits"]
    root, g, r = exp.root, exp.g, exp.report

    @contextmanager
    def worker(graph, home, report, label, dev):
        g.require(graph is g and home == root and report is r and dev == "gpu", label)
        with exp.worker(mode, label, 1) as srv, select(srv, True, False):
            yield srv

    first = r[group][-1]
    result = r["generic"] = {
        m: import_generic(g, root, s["targets"][0]) for m, s in first.items()
    }
    g.require(len(set(result.values())) == 1 and "Ok(" in result["stock"], result)
    r["loader"] = g.providers(root, r, first[reference]["targets"][0])
    r["isolation"] = isolation.run(g, root, r, worker)
    rejected = r["rejected"] = {}
    with worker(g, root, r, "session-faults", "gpu") as srv:
        for i, (name, reason) in enumerate(
            (
                ("early", "fused premature local query optimized_mir"),
                ("duplicate", "fused duplicate projection"),
                ("corrupt", "LRM1 damaged device export"),
                ("metadata", "stale metadata"),
            )
        ):
            with ExitStack() as stack:
                env = (
                    {"NATIVE_GATE": "1"}
                    if name == "metadata"
                    else {"RUSTC_GPU_SESSION_PROBE": name}
                )
                item = isolation.start(
                    g,
                    root,
                    r,
                    stack,
                    srv,
                    800 + i,
                    "probe-session-" + name,
                    root / "project",
                    1,
                    **env,
                )
                rec = item.folder / "rustc_lexer.json"
                if name == "metadata":
                    isolation.wait_for(item, "waiting")
                    Path(g.load(rec)["path"]).with_suffix(".rmeta").write_bytes(
                        b"invalid"
                    )
                    (item.folder / "resume").touch()
                rejected[name] = isolation.finish(g, srv, item, reason)
                if name != "metadata":
                    g.require(
                        not rec.exists()
                        and not list(
                            (item.target / "release/deps").glob("*rustc_lexer*")
                        ),
                        item.tag,
                    )
                    g.require(
                        (item.folder / "native.o").exists() == (name == "corrupt"), name
                    )
        # Malform the private lexer copy only. Its unchanged dependencies
        # can finish, but no lexer or consumer may reach publication.
        work, cfg, private = edits.project(g, root, r, g.LEX, prefix="invalid-")
        with (private / "src/lib.rs").open("a") as source:
            source.write("\nfn invalid( {\n")
        with ExitStack() as stack:
            bad = isolation.start(
                g, root, cfg, stack, srv, 880, "malformed-lexer", work, 1
            )
            rejected["syntax"] = isolation.finish(g, srv, bad, "native encode failed")
            g.require(
                "unclosed delimiter" in (bad.folder / "encode.err").read_text()
                and not (bad.folder / "input.qin").exists()
                and not (bad.folder / "rustc_lexer.json").exists()
                and not list((bad.target / "release/deps").glob("*rustc_lexer*")),
                bad.tag,
            )
        r["lexer_publication"] = isolation.publication(
            g, root, r, srv, count(810), lexer=True
        )
        r["recovered"] = g.build(root, r, srv, "after-session-faults", graph_id=890)
        g.parity([r["recovered"], first[reference]["targets"][0]])
    with worker(g, root, r, "session-edits", "gpu") as srv:
        r["edits"] = {
            case: edits.exercise(g, root, r, srv, case, 2 * i + 1)
            for i, case in enumerate(("leaf", "public", g.LEX, g.XID))
        }
    cleanup = shutil.copytree(root / "project", root / "cleanup")
    edits.replace(
        g,
        cleanup / "compiler/src/main.rs",
        "let value =",
        probes.CLEANUP + "\nlet value =",
    )
    with worker(g, root, r, "session-panic", "gpu") as srv:
        r["cleanup"] = [
            g.build(
                root,
                r,
                srv if i else None,
                "cleanup-session-" + str(i),
                graph_id=900,
                project=cleanup,
                cleanup=True,
            )
            for i in range(2)
        ]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--pilot", action="store_true", help="one warm pair, no cold scores"
    )
    cli.add_argument(
        "--workspace",
        action="store_true",
        help="prepared GX10 worktree instead of clean replay",
    )
    args = cli.parse_args()
    os.sched_setaffinity(0, POOL)
    exp = Indexed(args.workspace, False, args.pilot, modes=MODES)
    g, r, root = exp.g, exp.report, exp.root
    g.require(os.sched_getaffinity(0) == POOL, "CPU set")
    r.update(
        modes=MODES,
        session_selector="NATIVE_LEXER_SESSION",
        warmup=1,
        residency="one service per device warm, fresh per non-stock arm cold",
        cores={
            n: {
                k: int(Path(f"/sys/devices/system/cpu/cpu{n}/{k}").read_text())
                for k in ("cpu_capacity", "cpufreq/cpuinfo_max_freq")
            }
            for n in sorted(POOL)
        },
    )
    r["coverage"]["replaced"] = [
        "Session arms merge two lexer invocations, leaving four rustc children per target. Metadata stays on the host."
    ]
    for width in (1, 8):
        if not args.pilot:
            screen(exp, width, True, False)
        screen(exp, width, False, args.pilot)
    controls(exp)
    g.require(
        (not exp.checkout or exp.checkout() == r["checkout"])
        and exp.tools() == r["tools"],
        "changed inputs",
    )
    g.write(root / "results.json", r)
    print(root / "results.json")


if __name__ == "__main__":
    main()
