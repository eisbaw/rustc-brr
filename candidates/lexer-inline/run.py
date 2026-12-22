"""Measure device MIR simplification against the original exported graph."""

from collections import Counter
import json
import random
from statistics import median
import subprocess
import time
from pathlib import Path
import re
import runpy
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE / "lexer-exports"))
exports = runpy.run_path(str(BASE / "lexer-exports/run.py"))
lib, runtime = exports["lib"], exports["runtime"]
from inputs import FORK, invoke, require, sha, write
from reader import Reader
import consumers

CLIENTS = ("multi", "novel")


def prove_transform(original, compact):
    """Independently rebuild only the allowed PC changes on the diagnostic side."""
    a, b = (Reader(path.read_bytes()) for path in (original, compact))
    require(
        (a.rows, a.pool, a.scalars, a.elf) == (b.rows, b.pool, b.scalars, b.elf),
        compact,
    )
    require(a.bodies.keys() == b.bodies.keys(), compact)
    counts = Counter()
    for owner, body in a.bodies.items():
        resume = {pc for pc, x in body.code.items() if x.op == 17}
        require(
            len(resume) <= 1
            and all(
                not any(
                    (
                        body.code[i].normal,
                        body.code[i].other,
                        body.code[i].unwind,
                        body.code[i].args,
                    )
                )
                for i in resume
            ),
            owner,
        )
        index = {
            pc: j for j, pc in enumerate((i for i in body.code if i not in resume), 1)
        }
        index[0] = 0
        code = {}
        for pc, x in body.code.items():
            if pc in resume:
                counts["removed"] += 1
                continue
            if x.op == 12:
                require(x.unwind in resume, (owner, pc))
                x = x._replace(op=22, unwind=0)
                counts["calls"] += 1
            require(not x.unwind, (owner, pc))
            code[index[pc]] = x._replace(normal=index[x.normal], other=index[x.other])
        require(
            body._replace(code=code, entry=index[body.entry]) == b.bodies[owner], owner
        )
        counts["blocks"] += len(code)
    require(counts["removed"] == 26 and counts["calls"] == 130, counts)
    return dict(counts)


def metadata(folder, publication, *, full_dep=None):
    """Collect row membership in the instrumented encoder, independently of timing."""
    folder.mkdir(parents=True)
    job = json.loads(publication.read_text())
    cmd = job["cmd"]
    if full_dep:
        # The unmodified provider path needs the fork's own compatible dependency.
        i = cmd.index("--sysroot")
        del cmd[i : i + 2]
        cmd[cmd.index("--extern") + 1] = "unicode_xid=" + str(full_dep)
    cmd[cmd.index("--out-dir") + 1] = str(folder)
    cmd.extend(
        [f"-Zself-profile={folder}", "-Zself-profile-events=query-provider,query-keys"]
    )
    env = {} if full_dep else job["extra"]
    _, log = invoke(folder, "profile", cmd, extra=dict(env, RUSTC_GPU_META_TRACE="1"))
    stats = lib["pub"]["profile"](folder, log)
    defs = dict(re.findall(r"^GPU rmeta def (\d+) (.*)$", log, re.M))
    rows = Counter(
        (int(i), defs.get(i), name)
        for i, name in re.findall(r"^GPU rmeta row (\d+) (\w+)$", log, re.M)
    )
    require(sum(rows.values()) == stats["entries"], folder)
    if full_dep:
        require(stats["queries"]["typeck_root"] == 67, folder)
    else:
        deny = {
            "typeck_root",
            "thir_body",
            "mir_built",
            "mir_borrowck",
            "collect_and_partition_mono_items",
        }
        require(not (deny & stats["queries"].keys()), (folder, stats["queries"]))
    return defs, rows, stats


def differences(full, compact):
    a, before, ref = full
    b, after, actual = compact

    def rows(delta):
        return [(*k, n) for k, n in sorted(delta.items())]

    return dict(
        reference=ref,
        actual=actual,
        missing_defs=sorted(a.items() - b.items()),
        extra_defs=sorted(b.items() - a.items()),
        missing=rows(before - after),
        extra=rows(after - before),
    )


def comparison(base, candidate, case):
    old, new = (r["clients"][case]["specializations"] for r in (base, candidate))
    require(
        old["parents"] == new["parents"]
        and old["original_lexer"] == new["original_lexer"],
        case,
    )
    added = set(new["added"])
    extra = set(old["added"])
    prefixes = tuple("rustc_lexer::" + name + "::<" for name in consumers.GENERIC)
    wrappers = {k for k in extra if k.startswith(prefixes)}
    require(len(wrappers) == (12 if case == "multi" else 4), case)

    def edges(r, key):
        return Counter({(a, b): n for a, b, n in r[key]})

    ref = edges(new, "stock_edges")
    actual = edges(new, "actual_edges")
    return dict(
        removed=sorted(extra - added),
        retained=sorted(extra & added),
        introduced=sorted(added - extra),
        wrappers=sorted(wrappers),
        remaining_wrappers=sorted(k for k in added if k.startswith(prefixes)),
        missing_calls=[[a, b, n] for (a, b), n in sorted((ref - actual).items())],
        added_calls=[[a, b, n] for (a, b), n in sorted((actual - ref).items())],
    )


def client_quality(stock, path):
    results = {}
    rng = random.Random(149)
    for key in CLIENTS:
        expected = (stock / (key + ".out")).read_bytes()
        folders = {
            "stock": stock,
            **{m: path / m / "link" for m in ("baseline", "cpu", "gpu")},
        }
        samples = {m: [] for m in folders}
        for i in range(6):
            for mode in rng.sample(list(folders), len(folders)):
                exe = folders[mode] / ("exe-" + key)
                start = time.monotonic_ns()
                run = subprocess.run([exe], capture_output=True, timeout=8)
                elapsed = time.monotonic_ns() - start
                require(run.returncode == 0 and run.stdout == expected, exe)
                if i:
                    samples[mode].append(elapsed)
        results[key] = dict(
            process_ns=samples, median_ns={k: median(v) for k, v in samples.items()}
        )
    return results


def run():
    kernels = list(runtime["KERNELS"])
    kernels.insert(kernels.index("runtimeBlocks"), "runtimeInline")
    root = runtime["main"](HERE, extra_kernels=kernels)
    out = root / "comparison"
    out.mkdir()
    original = out / "control"
    invoke(
        out,
        "build-control",
        [
            "g++",
            "-x",
            "c++",
            "-std=c++17",
            "-O3",
            "-fno-strict-aliasing",
            BASE / "lexer-exports/worker.cu",
            "-o",
            original,
        ],
    )
    dep = out / "libunicode_xid.rlib"
    src = lib["resolved"]["derive"]["unicode_source"]("unicode-xid", "0.2.6")
    flags = [
        arg if arg != "-Cpanic=abort" else "-Cpanic=unwind"
        for arg in lib["pub"]["FLAGS"]
    ]
    invoke(out, "full-dependency", [FORK, *flags, src, "-o", dep])
    report = dict(control=sha(original.read_bytes()), compiler=sha(FORK.read_bytes()))
    for case in ("original", "edited"):
        stock = lib["clients"](root / case, root / "libunicode_xid.rlib")
        refs = {key: consumers.concrete(root, root / case, key) for key in CLIENTS}
        report[case] = dict(stock=stock)
        full = {}
        for policy in ("typed", "resolved"):
            path = out / case / policy
            path.mkdir(parents=True)
            folder = root / case / policy
            before = path / "prior.o"
            invoke(
                path,
                "original",
                [
                    original,
                    *(["--typed"] if policy == "typed" else []),
                    folder / "input.qin",
                    before,
                    "1",
                ],
            )
            row = report[case][policy] = dict(
                transform=prove_transform(before, folder / "gpu.o")
            )
            base = row["baseline"] = exports["trial"](
                root, path / "baseline", case, policy, FORK, before, refs
            )
            for device in ("gpu", "cpu"):
                target = path / device
                obj = folder / (device + ".o")
                current = row[device] = exports["trial"](
                    root, target, case, policy, FORK, obj, refs, direct_unwind=True
                )
                current["delta"] = {
                    key: comparison(base, current, key) for key in CLIENTS
                }
                print(
                    case,
                    policy,
                    device,
                    [
                        (
                            key,
                            len(d["remaining_wrappers"]),
                            len(d["retained"]),
                            len(d["introduced"]),
                        )
                        for key, d in current["delta"].items()
                    ],
                    flush=True,
                )
                for mode in ("metadata", "link"):
                    job = target / mode / "publish.json"
                    if mode not in full:
                        full[mode] = metadata(
                            out / case / "full" / mode, job, full_dep=dep
                        )
                    measured = metadata(target / ("profile-" + mode), job)
                    current[mode]["tables"] = differences(full[mode], measured)
                write(root / "progress.json", report)
            require(row["cpu"]["delta"] == row["gpu"]["delta"], (case, policy))
            row["quality"] = client_quality(root / case, path)
            for mode in ("metadata", "link"):
                require(
                    row["cpu"][mode]["metadata"] == row["gpu"][mode]["metadata"], mode
                )
            for label, obj, direct, reason in (
                ("old", before, True, "unexpected cleanup block"),
                ("new", folder / "gpu.o", False, "unknown opcode 22"),
            ):
                exports["publication"](
                    root,
                    path / ("wrong-" + label),
                    case,
                    policy,
                    FORK,
                    obj,
                    "metadata,link",
                    direct_unwind=direct,
                    reject=reason,
                )
    write(root / "results.json", report)
    print(root / "results.json", flush=True)


if __name__ == "__main__":
    run()
