"""Reconcile the archived GX10 compilation, linker and runtime comparisons."""

from collections import Counter
import re
import json
from pathlib import Path
from statistics import median
import struct
import sys
import run as audit

check, read, digest = audit.check, audit.read, audit.digest
fingerprint = audit.throughput.fingerprint


def packet(root, release, policy, row):
    pieces = [(root / "proof" / policy / "native/request").read_bytes()]
    for crate in ("rustc_lexer", "unicode_xid", "bench_input"):
        (lib,) = (release / "deps").glob("lib" + crate + "-*.rlib")
        if crate == "rustc_lexer":
            check(
                digest(lib) == row["import"]["archive"]
                and digest(lib.with_suffix(".rmeta")) == row["import"]["metadata"],
                "selected import",
            )
        pieces.append(lib.read_bytes())
    raw = b"".join(pieces)
    n = 6 + (len(raw) + 3) // 4
    request = (
        struct.pack("<6I", 0x31454950, n, *map(len, pieces))
        + raw
        + bytes(-len(raw) % 4)
    )
    hit = row["physical"]
    check(
        n * 4 == hit["upload"]
        and fingerprint(request) == hit["request"]
        and fingerprint(pieces[0]) == row["inner"]
        and fingerprint((release / "compiler").read_bytes()) == hit["object"],
        "PIE request",
    )


def timeline(data, libs, row):
    ops = data["kernels"]
    copies = data["copies"]
    names = [k[0] for k in ops]
    stages = "write_object selectArchives catalogDefinitions resolveSymbols emitDynamic copySections applyRelocations indexFrames commitImage publish".split()
    check(
        names[-len(stages) :] == stages
        and names.index("runtimeSeal") < names.index("lower_wide")
        and len({k[5] for k in ops} | {c[4] for c in copies}) == 1,
        "resident linker",
    )
    w = row["receipt"]["worker"]
    check(
        [c[:2] for c in copies]
        == [
            [1, w["upload_bytes"]],
            [2, w["terminal_bytes"]],
            *[[1, s["bytes"]] for s in libs[1:]],
            [1, row["physical"]["upload"] - 24],
        ]
        and copies[-1][3] <= ops[names.index("lower_wide")][3],
        "intermediate copy",
    )


def journey(root, extra):
    info = read(root / "identity.json")
    r = read(root / "results.json")
    check(
        r["checkout"]["pristine"]
        and info["parent_revision"] == r["checkout"]["parent"]
        and r["checkout"]["fork"] == info["fork"]["revision"]
        and all(info[k] == v for k, v in r["checkout"]["pin"].items())
        and r["command"]
        == "cargo build --frozen --jobs 8 --profile release --package compiler --message-format=json-render-diagnostics".split(),
        "checkout",
    )
    audit.workers(extra, info)
    records = audit.service_logs(root, r, info)
    targets = audit.edits(r)
    rows = list(audit.attempt_rows(r))
    attempts = {v["tag"]: v for v in rows}
    counts = Counter()
    samples = {}
    for folder in (root / "attempts").iterdir():
        tag = folder.name
        row = samples[tag] = read(folder / "sample.json")
        check(row == attempts.pop(tag), "attempt mismatch")
        counts["builds"] += 1
        counts["program"] += "physical" in row
        counts["library"] += "library" in row
        if "-" in row["mode"]:
            counts["native_noops"] += "-noop-" in tag
            counts["native_refusals"] += bool(row["exit"])
        pie = "-" in row["mode"] and (
            tag.startswith(("edit-", "linked-")) or tag.endswith("-pie")
        )
        audit.sample(folder, row, records, info, extra, pie=pie)
        if tag.startswith("edit-"):
            continue
        release = extra / "targets" / tag / "release"
        check(
            digest(release / "compiler") == row["binary"]
            and set(row["rebuilt"]) == audit.UNITS,
            "selected executable",
        )
        if pie:
            policy = row["mode"].split("-")[0]
            packet(root, release, policy, row)
            check(
                row["binary"] == digest(root / "proof" / policy / "linked/replay"),
                "independent replay",
            )
    check(
        not records
        and not attempts
        and len(rows) == len(samples) == 332
        and counts
        == r["counts"]
        == dict(
            builds=332, native_noops=12, native_refusals=32, program=188, library=184
        ),
        "missing attempts",
    )
    check(set(r["linked"]) == set(r["traces"]) == set(audit.POLICIES), "link policies")
    for policy, trace in r["linked"].items():
        row = trace["row"]
        check(
            row == samples[f"linked-{policy}-gpu"] and row["mode"] == policy + "-gpu",
            "link trace",
        )
        data = read(root / ("linked-" + policy) / "gpu/timeline.json")
        timeline(data, r["libraries"], row)
        audit.reject(
            "intermediate copy",
            timeline,
            dict(
                data, copies=data["copies"] + [[2, 43556, 0, 0, data["copies"][0][4]]]
            ),
            r["libraries"],
            row,
        )
        v = r["verification"][policy]
        check(
            v["brk"] == ["main", "lexer"]
            and v["panic"]["exit"] == 101
            and v["cuda"]["std"] == v["gnu"]["std"] == r["libraries"][1]
            and v["cuda"]["rejected"]["reason"] == "wrong std",
            "loader and origins",
        )
    panic = r["verification"]["cleanup"]["panic"]
    check(
        panic["exit"] == 101 and panic["diagnostic"].count("cleanup-marker") == 1,
        "cleanup",
    )
    result = dict(attempts=len(samples), primed_targets=targets)
    for phase in ("steady", "cold"):
        groups = r[phase]
        check(len(groups) == 4, "paired groups")
        names = {"stock", "disabled"} | {
            policy + "-" + variant
            for policy in audit.POLICIES
            for variant in ("gpu-pie", "gpu-gnu", "cpu-pie")
        }
        for i, group in enumerate(groups):
            check(set(group) == names, "comparison set")
            for name, row in group.items():
                mode = name.rsplit("-", 1)[0]
                check(
                    row["tag"] == f"{phase}-{i}-{name}"
                    and row["mode"] == mode
                    and row["output"] == group["stock"]["output"],
                    "wrong sample",
                )
                audit.build_clock(r, phase, mode, row)
                if i:
                    check(
                        len(row["runtime_ns"]) == 6
                        and min(row["runtime_ns"]) > 0
                        and median(row["runtime_ns"][1:]) == row["runtime_median_ns"],
                        "runtime samples",
                    )
        for name in names:
            m = r[phase + "_medians"][name]
            measured = groups[1:]
            check(
                m["total_ms"] == median(g[name]["total_ns"] / 1e6 for g in measured)
                and m["gap_10x_ms"]
                == median(
                    (g[name]["total_ns"] - g["stock"]["total_ns"] / 10) / 1e6
                    for g in measured
                )
                and m["runtime_ratio"]
                == median(
                    g[name]["runtime_median_ns"] / g["stock"]["runtime_median_ns"]
                    for g in measured
                ),
                "build summary",
            )
        for entry in ("resolved", "typed"):
            key = entry + "-gpu-pie"
            summary = r[phase + "_medians"][key]
            ratios = {}
            for metric, control in (
                ("speedup", "stock"),
                ("cpu_ratio", entry + "-cpu-pie"),
                ("static_ratio", entry + "-gpu-gnu"),
            ):
                ratios[metric] = median(
                    g[control]["total_ns"] / g[key]["total_ns"] for g in groups[1:]
                )
                check(summary[metric] == ratios[metric], "incorrect paired speedup")
            result[phase + "-" + entry] = ratios
    return result


def freshness(root):
    f = read(root / "results.json")
    modes = {p + "-" + d for p in audit.POLICIES for d in ("cpu", "gpu")}
    check(
        f["checkout"]["pristine"] and not f["failures"] and set(f["trials"]) == modes,
        "cleanup replay",
    )
    for mode, trial in f["trials"].items():
        policy, device = mode.split("-")
        base = trial["initial"]
        previous = None
        for phase in ("initial", "restart", "direct", "restore"):
            row = trial[phase]
            tag = mode + "-" + phase
            folder = root / "attempts" / tag
            saved = read(folder / "sample.json")
            check(all(row[k] == v for k, v in saved.items()), "freshness record")
            events = map(json.loads, (folder / "cargo.out").read_text().splitlines())
            fresh_by_name = {
                e["target"]["name"]: e["fresh"]
                for e in events
                if e["reason"] == "compiler-artifact"
            }
            check(
                set(fresh_by_name) == audit.UNITS
                and {name for name, fresh in fresh_by_name.items() if not fresh}
                == set(row["rebuilt"]),
                "Cargo events",
            )
            session = f["pools"][tag]["sessions"][device]
            direct = phase == "direct"
            check(
                row["tag"] == tag
                and row["binary"] == base["binary"]
                and row["output"] == base["output"]
                and row["exit"] == 0,
                tag,
            )
            noop = row if phase == "restart" else row["noop"]
            events = (
                (root / "attempts" / noop["tag"] / "cargo.out").read_text().splitlines()
            )
            fresh = {
                e["target"]["name"]
                for e in map(json.loads, events)
                if e["reason"] == "compiler-artifact" and e["fresh"]
            }
            check(
                not noop["rebuilt"]
                and fresh == audit.UNITS
                and noop["binary"] == row["binary"]
                and noop["import"] == row["import"],
                "no-op",
            )
            if phase == "restart":
                check(
                    not session["requests"] and row["import"] == base["import"],
                    "restart",
                )
                continue
            for fault in row["client_rejected"]:
                stale = root / "attempts" / (tag + "-stale-" + fault)
                check(
                    "stale LRM1 publisher policy" in (stale / "client.err").read_text()
                    and not (stale / "receipt.json").exists(),
                    "client rejection",
                )
            check(
                session["requests"][1]["nonce"] == row["worker_rejected"],
                "worker rejection",
            )
            selector = "# env-dep:RUSTC_GPU_INLINE_MIR"
            deps = (folder / "lexer.d").read_text().splitlines()
            check(
                [s for s in deps if s.startswith(selector)]
                == [selector + ("=1" if direct else "")]
                and row["deps"]["other"] == base["deps"]["other"],
                "tracked mode",
            )
            check(
                [row["opcodes"].get(k, 0) for k in ("12", "17", "22")]
                == ([0, 0, 130] if direct else [130, 26, 0])
                and digest(folder / "native.o") == row["receipt"]["object"],
                "cleanup packet",
            )
            check(
                session["inline_mir"] == direct
                and session["requests"][1]["response"]["error"] == 435
                and row["worker_rejected"]
                == policy + ("@cleanup" if direct else "@direct")
                and row["client_rejected"] == ["policy", "absent", "environment"],
                "stale request",
            )
            check(
                set(row["rebuilt"])
                == ({"rustc_lexer", "compiler"} if previous else audit.UNITS)
                and row["import"]
                == {k: row["receipt"][k] for k in ("archive", "metadata")}
                and (row["import"]["metadata"] != base["import"]["metadata"]) == direct
                and (row["import"] != base["import"]) == direct,
                "invalidated targets",
            )
            if previous:
                bad = row["crossed"]
                failed = root / "attempts" / bad["tag"]
                message = (
                    "LRM1 unexpected cleanup block"
                    if direct
                    else "LRM1 unknown opcode 22"
                )
                check(
                    bad["exit"]
                    and bad["receipt"]["encode"]["code"] == 1
                    and message in (failed / "encode.err").read_text()
                    and digest(failed / "native.o") == previous["receipt"]["object"]
                    and bad["receipt"]["packet"]
                    == row["receipt"]["packet"]
                    == previous["receipt"]["packet"],
                    "crossed response",
                )
            previous = row
    return sorted(modes)


def standalone(runtime, linker, journey):
    host, device, fused = [read(d / "results.json") for d in (runtime, linker, journey)]
    for key in ("source", "fork", "sysroot", "physical", "lexer"):
        check(host[key] == device[key], "original inputs")
    inputs = [(Path(i["path"]).name, i["sha256"]) for i in host["inputs"]]
    check(
        inputs == [(Path(i["path"]).name, i["sha256"]) for i in device["inputs"]]
        and fused["libraries"] == device["libraries"],
        "link inputs",
    )
    for case in ("native", "cleanup"):
        name = case + ".o"
        check(
            digest(runtime / name) == digest(linker / name) == dict(inputs)[name],
            "original object",
        )
        for mode in ("gpu", "cpu"):
            row = device["cases"][case][mode]
            check(
                digest(linker / (case + "-" + mode) / "compiler")
                == row["sha256"]
                == device["cases"][case]["gpu"]["sha256"]
                and row["elf"]["brk"] == ["main", "lexer"]
                and row["guards"]
                == dict(
                    range=1,
                    type=1,
                    unresolved=14,
                    truncated=1,
                    duplicate=1,
                    wrong_archive=14,
                ),
                "link controls",
            )
            check(
                row["runtime"]["std"] == device["libraries"][1]
                and row["runtime"]["rejected"]["reason"] == "wrong std"
                and (
                    mode == "cpu"
                    or row["panic"].count("cleanup-marker") == int(case == "cleanup")
                ),
                "runtime provider",
            )
    native = device["cases"]["native"]["gpu"]
    trace = device["profile"]
    check(
        [k[0] for k in trace["kernels"]]
        == "selectArchives catalogDefinitions resolveSymbols emitDynamic copySections applyRelocations indexFrames".split()
        and [c[:2] for c in trace["copies"]]
        == [
            *[[1, s["bytes"]] for s in device["libraries"][1:]],
            [1, native["upload"]],
            [2, 262176],
        ],
        "standalone trace",
    )
    check(
        all(
            fused["linked"][p]["row"]["binary"] == native["sha256"]
            for p in audit.POLICIES
        ),
        "integrated product",
    )
    for case in ("native", "cleanup"):
        for mode in ("static", "shared"):
            key = case + "-" + mode
            diag = host["diagnostics"][key]
            provider = diag["runtime"]
            check(
                digest(runtime / key / "compiler") == diag["sha256"]
                and diag["panic"].count("cleanup-marker") == int(case == "cleanup"),
                "host diagnostic",
            )
            if mode == "static":
                check(provider.get("std") is None, "static runtime")
            else:
                check(
                    provider["std"] == device["libraries"][1]
                    and provider["rejected"]["reason"] == "wrong std",
                    "shared runtime",
                )
    groups = host["groups"]
    check(len(groups) == 4, "GNU pairs")
    for i, group in enumerate(groups):
        for mode in ("static", "shared"):
            row = group[mode]
            check(
                digest(runtime / f"trial-{i}-{mode}" / "compiler") == row["sha256"]
                and row["sha256"] == host["diagnostics"]["native-" + mode]["sha256"]
                and row["total_ns"] == row["prepare_ns"] + row["gnu_ns"],
                "GNU product",
            )
    ratio = median(
        g["static"]["total_ns"] / g["shared"]["total_ns"] for g in groups[1:]
    )
    check(ratio == host["paired"], "shared adaptation")
    result = {"static_over_shared": ratio}
    for phase in ("cold", "persistent"):
        groups = device[phase]
        check(len(groups) == 4, "link pairs")
        for i, group in enumerate(groups):
            for mode in ("cpu", "gpu", "gnu"):
                row = group[mode]
                check(
                    digest(linker / f"{phase}-{i}-{mode}" / "compiler")
                    == row["digest"]
                    == device["cases"]["native"][mode]["sha256"],
                    "link timing product",
                )
                if mode == "gnu":
                    elapsed = row["gnu_ns"] + row["prepare_ns"]
                elif phase == "cold":
                    elapsed = row["exit_ns"] - row["start_ns"]
                    check(
                        row["through_output_ns"] == row["end_ns"] - row["start_ns"]
                        and row["service_ns"] <= row["end_ns"] - row["begin_ns"],
                        "cold first output",
                    )
                else:
                    elapsed = row["end_ns"] - row["begin_ns"]
                check(row["total_ns"] == elapsed, "link denominator")
        for mode in ("cpu", "gnu"):
            ratio = median(
                g[mode]["total_ns"] / g["gpu"]["total_ns"] for g in groups[1:]
            )
            check(ratio == device[phase + "_medians"][mode]["vs_gpu"], "link ratio")
            result[phase + "-" + mode] = ratio
    return result


def quality(folder, origin):
    q = read(folder / "results.json")
    check(
        q["source"] == digest(origin / "results.json")
        and q["identity"]["fork"] == read(origin / "identity.json")["fork"],
        "runtime source",
    )
    profiles = {
        "stock/stock",
        "resolved/llvm",
        "stock/base-gpu",
        "stock/hot-gpu",
        "resolved/base-gpu",
        "resolved/hot-gpu",
    }
    names = {
        f"{lexer}/{compiler}"
        for lexer in ("stock", "resolved")
        for compiler in ("stock", "llvm", "base-cpu", "base-gpu", "hot-cpu", "hot-gpu")
    }
    check(set(q["profiles"]) == profiles and len(q["trials"]) == 4, "profiles")
    for name, obj in q["objects"].items():
        path = folder / name / "consumer.o"
        asm = (path.parent / "disassembly").read_text()
        ops = Counter(re.findall(r"^\s*[0-9a-f]+:\s+[0-9a-f]{8}\s+(\S+)", asm, re.M))
        check(
            ops == obj["opcodes"]
            and ops.total() == obj["instructions"]
            and ops["ret"]
            and digest(path) == obj["sha256"]
            and path.stat().st_size == obj["size"]
            and fingerprint(path.read_bytes()) == obj["object"],
            "consumer code",
        )
    cases = {"startup", "frozen", "scaled", "unicode"}
    for i, group in enumerate(q["trials"]):
        check(set(group) == names, "runtime cells")
        for name, row in group.items():
            saved = read(folder / str(i) / name / "result.json")
            check(row == dict(saved, runtime=row["runtime"]), "compile log")
            check(
                set(row["runtime"]) == cases
                and all(
                    len(times) == 6 and min(times) > 0
                    for times in row["runtime"].values()
                ),
                "runtime samples",
            )
            if name.endswith(("-gpu", "-cpu")):
                obj = q["objects"][name.split("-")[0].replace("/", "-")]
                check(
                    row["binary"] == group[name[:-3] + "cpu"]["binary"]
                    and all(
                        row["physical"][k] == obj[k] for k in ("request", "object")
                    ),
                    "runtime attribution",
                )
            if i == 3 and name in profiles:
                check(
                    q["profiles"][name]["sha256"] == row["binary"]
                    and q["profiles"][name]["total"] > 0,
                    "different profile",
                )
    for name in names:
        for case in cases:
            pairs = [
                (
                    median(g[name]["runtime"][case][1:]),
                    median(g["stock/stock"]["runtime"][case][1:]),
                )
                for g in q["trials"][1:]
            ]
            check(
                q["medians"][name][case]
                == dict(
                    ms=median(t / 1e6 for t, _ in pairs),
                    ratio=median(t / ref for t, ref in pairs),
                ),
                "runtime denominator",
            )
    return q["medians"]["resolved/hot-gpu"]["scaled"]["ratio"]


if __name__ == "__main__":
    extra, one, two, hot, runtime, linker, fresh = map(Path, sys.argv[1:])
    print(
        json.dumps(
            dict(
                journeys=[journey(d, extra / d.name) for d in (one, two)],
                scaled=quality(hot, one),
                standalone=standalone(runtime, linker, one),
                cleanup=freshness(fresh),
            ),
            indent=2,
        )
    )
