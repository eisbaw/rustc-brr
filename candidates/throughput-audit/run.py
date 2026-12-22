"""Audit the archived original-program Cargo replay and register negative controls."""

from collections import Counter
import hashlib
import json
from pathlib import Path
from statistics import median
import re
import sys

import throughput

check, read, reject = throughput.check, throughput.read, throughput.reject
IDENTITY = "7956a3a5a60edb8dfd5048ad291b9b10450fdafb490875f0735b2101d98fc739"
UNITS = {"bench_input", "rustc_lexer", "unicode_xid", "compiler"}
POLICIES = ("typed", "resolved")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def workers(root, info):
    for device in ("cpu", "gpu"):
        check(
            digest(root / "shared" / device) == info["workers"][device]["sha256"],
            "worker digest",
        )


def service_logs(root, report, info):
    # Reconcile physical worker records, including failed builds and edit sequences.
    records = {}
    for name, session in report["sessions"].items():
        for device, stats in session["servers"].items():
            folder = root / name / device
            lines = (folder / "service.log").read_text().splitlines()
            check(
                lines[0]
                == f"listening pid={stats['pid']} version={info['backend']['native']}"
                and read(folder / "stats.json") == stats,
                "service",
            )
            check(bool(int(stats["device"])) == (device == "gpu"), "wrong device")
            for line in lines:
                if not line.strip():
                    continue
                kind, *fields = line.split()
                if kind not in ("library", "request"):
                    continue
                entry = dict(x.split("=", 1) for x in fields)
                key = (device, kind, int(entry["nonce"]))
                check(key not in records, "duplicate nonce")
                records[key] = entry, session
    return records


def consume(records, device, kind, row):
    key = (device, kind, int(row["nonce"]))
    check(key in records, "unknown request")
    data, session = records.pop(key)
    check(
        data == {k: str(v) for k, v in row.items() if k != "queue_us"},
        "crossed request",
    )
    return session


def bind(q, imported):
    check({k: q[k] for k in ("archive", "metadata")} == imported, "stale import")


def command(args, selected):
    check(
        [a for a in args if a.startswith("rustc_lexer=")]
        == ["rustc_lexer=" + selected],
        "wrong archive",
    )


def product(artifacts, target):
    expected = str(target / "release/compiler")
    compiler = artifacts["compiler"]
    check(
        compiler["executable"] == expected and compiler["filenames"] == [expected],
        "redirected product",
    )


def sample(folder, row, records, info, extra, *, pie=False):

    tag = folder.name
    check(row["tag"] == tag and read(folder / "sample.json") == row, tag)
    events = [json.loads(s) for s in (folder / "cargo.out").read_text().splitlines()]
    artifacts = {
        e["target"]["name"]: e for e in events if e["reason"] == "compiler-artifact"
    }
    check(
        events[-1] == dict(reason="build-finished", success=not row["exit"]),
        "Cargo exit",
    )
    check(
        set(row["rebuilt"]) == {k for k, e in artifacts.items() if not e["fresh"]},
        "Cargo freshness",
    )
    check(
        all(e["profile"]["opt_level"] == "3" for e in artifacts.values()),
        "optimization level",
    )
    remote = Path(info["rustc"]).parents[6] / folder.parents[1].name
    target = Path(row.get("target", remote / "targets" / tag))
    check(
        target.parent == remote / "targets"
        and set(artifacts) == UNITS - ({"compiler"} if row["exit"] else set()),
        "Cargo coverage",
    )
    if not row["exit"]:
        product(artifacts, target)
    if row["mode"] in ("stock", "disabled"):
        check(
            not row["dispatch"] and not ("library" in row or "physical" in row),
            "ordinary dispatch",
        )
        return
    policy, device = row["mode"].split("-")
    cfg = read(folder / "config.json")
    env = cfg["program_env"]
    check(
        env["GPU_WHOLE_DIGEST"] == info["workers"][device]["sha256"]
        and env.get("RUSTC_GPU_PIE") == ("1" if pie else None)
        and env["GPU_WHOLE_SERVER"] == cfg["worker"] == str(remote / "shared" / device)
        and (not cfg["program"] or env["GPU_SSA_MASK"] == "31"),
        "worker selection",
    )
    check(
        cfg["policy"] == policy
        and cfg["original_mir"]
        and Path(cfg["worker"]).name == device
        and cfg["stock"] == info["rustc"]
        and cfg["fork"] == info["candidate"]["rustc"],
        "driver pin",
    )
    sent = row["dispatch"]
    for unit, at in sent.items():
        cmd = read(folder / (unit + ".dispatch"))
        check(cmd["begin_ns"] == at and cmd["command"][0] == info["rustc"], "command")
    check(
        ("rustc_lexer" in sent) == ("library" in row) == ("receipt" in row),
        "lexer accounting",
    )
    check(
        ("compiler" in sent and cfg["program"] == "native" and not row["exit"])
        == ("physical" in row),
        "consumer accounting",
    )
    if "compiler" in sent:
        args = read(folder / "compiler.dispatch")["command"]
        (selected,) = [
            s for s in artifacts["rustc_lexer"]["filenames"] if s.endswith(".rlib")
        ]
        command(args, selected)
        if tag.startswith(("steady-", "cold-")):
            archive = extra / "targets" / tag / "release/deps" / Path(selected).name
            check(digest(archive) == row["receipt"]["archive"], "selected library")
        target = Path(
            row.get("target", Path(cfg["worker"]).parents[1] / "targets" / tag)
        )
        check(
            Path(selected).parent == target / "release/deps"
            and "opt-level=3" in args
            and "codegen-units=16" in args,
            "target",
        )
    if "library" in row:
        q = row["receipt"]
        hit = row["library"]
        consume(records, device, "library", hit)
        check(
            hit["tag"] == tag
            and int(hit["typed"]) == (policy == "typed")
            and hit["status"] == "0"
            and int(hit["nonce"]) == q["library_nonce"],
            "library",
        )
        check(
            q == read(folder / "receipt.json")
            and q["accepted_ns"] // 1000
            <= int(hit["begin"])
            <= int(hit["complete"])
            <= q["finished_ns"] // 1000,
            "library clock",
        )
        check(
            digest(folder / "input.qin") == q["packet"]
            and digest(folder / "native.o") == q["object"],
            "native packet",
        )
        if "compiler" in sent:
            check(q["published_ns"] <= sent["compiler"], "unpublished import")
            bind(q, row["import"])
        env = q["encode"]["extra"]
        check(
            env["RUSTC_GPU_INTERN"] == env["RUSTC_GPU_EXPORT"] == "1"
            and "GPU LRM1 admitted=35" in (folder / "encode.err").read_text(),
            "metadata publication",
        )
    if "physical" in row:
        job = row["program"]
        j = row["physical"]
        session = consume(records, device, "request", j)
        check(
            job == read(folder / "program.json")
            and job["pid"] == session["program_pids"][device]
            and job["command"]
            == [cfg["fork"], *args[1:], "--sysroot", cfg["sysroot"]]
            + (
                ["-Ztime-passes", "-Ztime-passes-format=json"]
                if tag.startswith("clock-")
                else []
            ),
            "backend invocation",
        )
        bind(job, row["import"])
        log = (folder / "program.err").read_text()
        check(
            f"GPU resident nonce={j['nonce']} " in log
            and f"GPU receipt crate=compiler request={j['request']} object={j['object']} pid={job['pid']}"
            in log,
            "backend receipt",
        )
        check(
            j["flags"] == 248
            and j["ok"] == 1
            and j["magic"] == ("31454950" if pie else "37555047")
            and job["start_ns"] // 1000
            <= j["sent"]
            <= j["begin"]
            <= j["complete"]
            <= job["end_ns"] // 1000,
            "backend clock",
        )
        if "library" in row:
            check(int(hit["tid"]) == j["tid"], "crossed service")
    if row["exit"]:
        check(not (folder / "program.json").exists(), "backend on refusal")


def timing(row, launch):
    check(
        row["total_ns"] == row["start_ns"] + row["elapsed_ns"] - launch
        and launch <= row["start_ns"]
        and row["elapsed_ns"] >= row["cargo_ns"] > 0
        and all(
            row["start_ns"] <= t <= row["start_ns"] + row["elapsed_ns"]
            for t in [
                *row["dispatch"].values(),
                *(
                    row["receipt"][k]
                    for k in ("begin_ns", "published_ns")
                    if "receipt" in row
                ),
                *(
                    row["program"][k]
                    for k in ("begin_ns", "end_ns")
                    if "program" in row
                ),
            ]
        ),
        "timing boundary",
    )


def attempt_rows(obj):
    if isinstance(obj, dict):
        if "rebuilt" in obj:
            yield obj
        else:
            for v in obj.values():
                yield from attempt_rows(v)
    if isinstance(obj, list):
        for v in obj:
            yield from attempt_rows(v)


def build_clock(report, phase, mode, row):
    tag = row["tag"]
    launch = row["start_ns"]
    if phase == "cold" and mode not in ("stock", "disabled"):
        launch = report["sessions"][tag]["launch_ns"]
        session = report["sessions"][tag]
        (server,) = session["servers"].values()
        check(
            row["launch_ns"]
            == launch
            <= server["begin_us"] * 1000
            <= server["ready_us"] * 1000
            <= launch + session["startup_ns"]
            <= row["start_ns"],
            "launch",
        )
    timing(row, launch)


def builds(report, extra):
    result = {}
    for phase in ("steady", "cold"):
        warm, *groups = report[phase]
        check(len(groups) == 3 and len(warm) == 12, phase)
        for i, group in enumerate([warm, *groups]):
            check(group.keys() == warm.keys(), phase)
            for mode, row in group.items():
                tag = f"{phase}-{i}-{mode}"
                check(
                    row["tag"] == tag
                    and set(row["rebuilt"]) == UNITS
                    and row["output"] == group["stock"]["output"],
                    "clean target",
                )
                build_clock(report, phase, mode, row)
                folder = extra / "targets" / tag / "release"
                check(
                    digest(folder / "compiler") == row["binary"], "selected executable"
                )
                if "receipt" in row:
                    check(
                        row["receipt"]["published_ns"]
                        <= row["start_ns"] + row["elapsed_ns"],
                        "archive time",
                    )
                if i:
                    check(
                        median(row["runtime_ns"][1:]) == row["runtime_median_ns"],
                        "runtime",
                    )
        for policy in POLICIES:
            mode = policy + "-gpu-native"
            cpu = policy + "-cpu-native"
            rows = [g[mode] for g in groups]
            pairs = list(zip(groups, rows, strict=True))
            stats = report[phase + "_medians"][mode]
            values = dict(
                total_ms=median(x["total_ns"] for x in rows) / 1e6,
                speedup=median(
                    g["stock"]["total_ns"] / x["total_ns"] for g, x in pairs
                ),
                cpu_ratio=median(g[cpu]["total_ns"] / x["total_ns"] for g, x in pairs),
                runtime_ratio=median(
                    x["runtime_median_ns"] / g["stock"]["runtime_median_ns"]
                    for g, x in pairs
                ),
                gap_10x_ms=median(
                    x["total_ns"] - g["stock"]["total_ns"] / 10 for g, x in pairs
                )
                / 1e6,
            )
            check(
                all(abs(stats[k] - v) < 1e-8 for k, v in values.items()),
                "paired measurements",
            )
            result[phase + "-" + policy] = values
    return result


def edits(report):
    targets = set()
    for group in report["edits"]:
        for mode, base in group["prime"].items():
            for initial, change, undo in (
                ("prime", "consumer", "restore"),
                ("prime-library", "library", "revert"),
                ("prime-api", "breaking", "repair"),
            ):
                prime, edited, restored = (
                    group[k][mode] for k in (initial, change, undo)
                )
                clean = group["references"][change][mode]
                check(
                    all(
                        prime[k] == restored[k]
                        and (
                            edited[k] == clean[k]
                            if change != "breaking"
                            else restored[k] == group["references"]["repair"][mode][k]
                        )
                        for k in ("binary", "archive", "metadata")
                    ),
                    "edit artifacts",
                )
                check(
                    prime["target"] == edited["target"] == restored["target"]
                    and prime["target"] not in targets
                    and clean["target"] != prime["target"],
                    "shared prime",
                )
                targets.add(prime["target"])
                check(
                    set(prime["rebuilt"]) == UNITS
                    and set(clean["rebuilt"])
                    == UNITS - ({"compiler"} if change == "breaking" else set()),
                    "reference freshness",
                )
                check(
                    prime["sources"]
                    == restored["sources"]
                    == base["sources"]
                    != edited["sources"]
                    == clean["sources"],
                    "sources",
                )
                check(
                    prime["output"] == restored["output"] == base["output"], "restore"
                )
                if change == "breaking":
                    check(
                        edited["exit"] == clean["exit"] == 101
                        and edited["expected_error"]
                        == clean["expected_error"]
                        == "E0603",
                        "API",
                    )
                    check(
                        restored["output"]
                        == group["references"]["repair"][mode]["output"],
                        "repair",
                    )
                else:
                    check(
                        edited["output"]
                        == clean["output"]
                        == group[change]["stock"]["output"]
                        != base["output"],
                        "semantic edit",
                    )
                    if change == "consumer":
                        check(
                            edited["archive"] == prime["archive"]
                            and edited["rebuilt"] == ["compiler"],
                            "leaf",
                        )
                    else:
                        check(
                            edited["archive"] != prime["archive"]
                            and set(edited["rebuilt"]) == {"rustc_lexer", "compiler"},
                            "library invalidation",
                        )
            noop = group["noop"][mode]
            check(
                not noop["rebuilt"]
                and not noop["worker_requests"]
                and noop["binary"] == restored["binary"]
                and noop["target"] == restored["target"],
                "no-op",
            )
    check(
        set(report["stale"]) == {p + "-" + d for p in POLICIES for d in ("cpu", "gpu")},
        "stale modes",
    )
    for mode, item in report["stale"].items():
        restored = item["recovery"]
        reference = report["edits"][-1]["references"]["consumer"][mode]
        check(
            all(restored[k] == reference[k] for k in ("sources", "output", "binary"))
            and restored["worker_requests"] == ["request"],
            "failed recovery",
        )
        for name in ("rejected", "rejected_metadata"):
            failed = item[name]
            check(
                failed["exit"] == 101
                and not failed["worker_requests"]
                and failed["target"] == restored["target"],
                "unexpected work",
            )
        check(
            item["rejected"]["expected_error"] == "stale dependency"
            and item["rejected_metadata"]["expected_error"]
            == "stale dependency metadata"
            and not item["recovery"]["exit"],
            "stale dependency isolation",
        )
    check(len(targets) == 54, "edit coverage")
    return len(targets)


def proof(root, r):
    panic = (root / "proof/typed/cleanup/panic.err").read_text()
    check(
        panic == r["proof"]["typed-cleanup"]["panic"]["diagnostic"]
        and panic.count("cleanup-marker") == 1
        and "forced-after-input" in panic,
        "cleanup",
    )
    times = {}
    for policy in POLICIES:
        trace = r["traces"][policy]
        ref = trace["row"]
        proof = r["proof"][policy + "-native"]
        folder = root / "proof" / policy / "native"
        (exe,) = [p for p in folder.glob("compiler-*") if not p.suffix]
        sha = dict(
            binary=digest(exe),
            inventory=digest(folder / "out"),
            obj=digest(folder / "native.o"),
            request=digest(folder / "request"),
        )
        manifest = read(folder / "manifest/manifest.json")
        check(
            all(
                throughput.fingerprint((folder / name).read_bytes())
                == ref["physical"][key]
                for name, key in (("request", "request"), ("native.o", "object"))
            ),
            "physical object",
        )
        check(
            sha == manifest["sha256"] == proof["sha256"]
            and sha["binary"] == proof["release"] == ref["binary"],
            "code origin",
        )
        check(
            all(
                manifest[k] == proof[k] == n
                for k, n in dict(placements=60, functions=58, cgus=6).items()
            )
            and [x["exit"] for x in proof["traps"]] == [-5, -5],
            "backend coverage",
        )
        timeline = read(root / ("trace-" + policy) / "gpu/timeline.json")
        kernels = timeline["kernels"]
        names = [k[0] for k in kernels]
        split = names.index("runtimeSeal") + 1
        check(
            names == trace["kernels"]
            and timeline["copies"] == trace["copies"]
            and all(k[5] == trace["context"] and k[3] < k[4] for k in kernels),
            "timeline",
        )
        for field, part in (
            ("lexer_us", kernels[:split]),
            ("program_us", kernels[split:]),
        ):
            check(
                sum(k[4] - k[3] for k in part) / 1000 == trace[field], "kernel duration"
            )
        copies = trace["copies"]
        check(
            all(copies[0][3] <= k[3] < k[4] <= copies[1][2] for k in kernels[:split])
            and all(copies[2][3] <= k[3] < k[4] for k in kernels[split:]),
            "transfer order",
        )
        check(
            [(x[0], x[1]) for x in copies]
            == [
                (1, ref["receipt"]["worker"]["upload_bytes"]),
                (2, ref["receipt"]["worker"]["terminal_bytes"]),
                (1, ref["physical"]["upload"]),
            ]
            and copies[0][3] <= copies[1][2] <= copies[1][3] <= copies[2][2]
            and all(x[-1] == trace["context"] for x in copies),
            "serialization",
        )
        check(
            trace["kernels"][-7:]
            == [
                "runtimeSeal",
                "simplify",
                "transform",
                "lower_wide",
                "plan",
                "write_object",
                "publish",
            ],
            "backend stages",
        )
        for group in r["cold"] + r["steady"]:
            for device in ("cpu", "gpu"):
                sample = group[policy + "-" + device + "-native"]
                check(
                    sample["binary"] == ref["binary"]
                    and all(
                        sample["physical"][k] == ref["physical"][k]
                        for k in ("request", "object")
                    )
                    and all(
                        sample["receipt"][k] == ref["receipt"][k]
                        for k in ("packet", "elf", "object", "metadata", "archive")
                    ),
                    "trace mismatch",
                )
        mode = policy + "-gpu-native"
        for name in ("multi", "novel"):
            check(
                digest(root / "clients" / mode / (name + ".out"))
                == r["clients"][mode][name]["stream"]
                == digest(root / "clients/stock" / (name + ".out")),
                "caller",
            )
        check("E0597" in (root / "clients" / mode / "escape.err").read_text(), "borrow")
        profile = r["timing"][mode]
        (linker,) = [
            x["time"] * 1000 for x in profile["passes"] if x["pass"] == "run_linker"
        ]
        stderr = (root / "attempts" / ("clock-" + mode) / "program.err").read_text()
        (observed,) = [
            json.loads(line[6:])["time"]
            for line in stderr.splitlines()
            if line.startswith("time: {") and '"pass":"run_linker"' in line
        ]
        check(linker == observed * 1000, "raw linker")
        check(abs(linker - profile["linker_us"] / 1000) < 1e-6, "linker clock")
        times[policy] = dict(
            linker_ms=linker,
            lexer_us=trace["lexer_us"],
            consumer_us=trace["program_us"],
        )
    return times


def real(root, extra):
    r, info = read(root / "results.json"), read(root / "identity.json")
    check(
        digest(root / "identity.json") == IDENTITY
        and r["checkout"]["pristine"]
        and r["checkout"]["parent"] == info["parent_revision"]
        and all(info[k] == v for k, v in r["checkout"]["pin"].items()),
        "checkout",
    )
    check(
        r["command"]
        == "cargo build --frozen --jobs 8 --profile release --package compiler --message-format=json-render-diagnostics".split(),
        "frozen command",
    )
    workers(extra, info)
    records = service_logs(root, r, info)
    controls = [
        reject(
            "worker digest",
            workers,
            extra,
            dict(info, workers=dict(info["workers"], gpu=info["workers"]["cpu"])),
        )
    ]
    sample_row = r["cold"][1]["typed-gpu-native"]
    controls.extend(
        [
            reject("timing boundary", timing, sample_row, sample_row["start_ns"]),
            reject(
                "wrong archive",
                command,
                sample_row["program"]["command"],
                "/other/liblexer.rlib",
            ),
            reject(
                "stale import",
                bind,
                sample_row["receipt"],
                dict(sample_row["import"], metadata="other"),
            ),
            reject(
                "crossed request",
                consume,
                records.copy(),
                "gpu",
                "request",
                dict(sample_row["physical"], tid=-1),
            ),
        ]
    )
    changed = dict(r["traces"], typed=dict(r["traces"]["typed"], program_us=0.001))
    controls.append(reject("kernel duration", proof, root, dict(r, traces=changed)))
    controls.append(reject("stale modes", edits, dict(r, stale={})))
    controls.append(
        reject(
            "redirected product",
            product,
            dict(
                compiler=dict(
                    executable="/other/compiler", filenames=["/other/compiler"]
                )
            ),
            Path("/selected"),
        )
    )
    counts = Counter()

    attempts = {q["tag"]: q for q in attempt_rows(r)}
    diagnostics = {
        kind + "-" + mode
        for kind, group in (("clock", r["timing"]), ("memory", r["memory"]))
        for mode in group
    }
    check(
        len(diagnostics) == 16 and diagnostics.isdisjoint(attempts), "diagnostic tags"
    )
    for d in (root / "attempts").iterdir():
        row = read(d / "sample.json")
        if d.name in diagnostics:
            diagnostics.remove(d.name)
        else:
            check(row == attempts.pop(d.name), "sample mismatch")
        sample(d, row, records, info, extra)
        counts["builds"] += 1
        counts["program"] += "physical" in row
        counts["library"] += "library" in row
        if "-" in row["mode"]:
            counts["native_noops"] += "-noop-" in d.name
            counts["native_refusals"] += bool(row["exit"])
    check(
        not attempts
        and not diagnostics
        and not records
        and counts
        == r["counts"]
        == dict(
            builds=378, library=228, program=178, native_noops=12, native_refusals=32
        ),
        "coverage",
    )
    return dict(
        counts=counts,
        measurements=builds(r, extra),
        independent_primes=edits(r),
        diagnostics=proof(root, r),
        guards=controls,
    )


def inventory(folder):
    log = (folder / "profile.err").read_text()
    defs = dict(re.findall(r"^GPU rmeta def (\d+) (.*)$", log, re.M))
    rows = Counter(
        (int(i), defs.get(i), name)
        for i, name in re.findall(r"^GPU rmeta row (\d+) (\w+)$", log, re.M)
    )
    check(len(defs) == 384, "definition inventory")
    return defs, rows


def mono(path, caller):
    lines = (path / (caller + "-verbose.out")).read_text().splitlines()
    keys = {re.fullmatch(r"MONO_ITEM fn (.+) @@ \S+\[\w+\]", line)[1] for line in lines}
    check(len(keys) == len(lines) and keys, "ambiguous instance")
    return keys


def inline_screen(root):
    r, m = read(root / "results.json"), read(root / "measurements.json")
    durations = []
    for case in ("original", "edited"):
        stock = root / case
        comp = root / "comparison" / case
        for policy in POLICIES:
            folder = comp / policy
            prof = m[case][policy]["gpu"]
            check(
                digest(stock / policy / "gpu.o")
                == prof["sha"]
                == digest(stock / policy / "cpu.o"),
                "device packet",
            )
            (kernel,) = [k for k in prof["trace"]["kernels"] if k[0] == "runtimeInline"]
            durations.append((kernel[4] - kernel[3]) / 1000)
            for device in ("cpu", "gpu"):
                out = folder / device
                sample = r[case][policy][device]
                check(
                    "E0597" in (out / "link/escape.err").read_text()
                    and (
                        case == "edited"
                        or "owner parent or root identity"
                        in (out / "parent/publish.err").read_text()
                    ),
                    "publication controls",
                )
                for mode, n in (("metadata", 5262), ("link", 5503)):
                    defs, full = inventory(comp / "full" / mode)
                    actual, rows = inventory(out / ("profile-" + mode))
                    missing = sorted([*key, v] for key, v in (full - rows).items())
                    check(
                        defs == actual
                        and full.total() == n
                        and not rows - full
                        and missing == sample[mode]["tables"]["missing"]
                        and len(missing) == (34 if mode == "link" else 0)
                        and all(
                            t == "deduced_param_attrs" and v == 1
                            for _, _, t, v in missing
                        ),
                        "metadata",
                    )
                old = Counter()
                new = Counter()
                for caller in ("multi", "novel"):
                    ref = mono(stock, caller)
                    before = mono(folder / "baseline/link", caller)
                    after = mono(out / "link", caller)
                    check(
                        ref < after < before
                        and sorted(after - ref)
                        == sample["clients"][caller]["specializations"]["added"],
                        "specializations",
                    )
                    check(
                        digest(stock / (caller + ".out"))
                        == digest(out / "link" / (caller + ".out"))
                        == sample["clients"][caller]["stream"],
                        "outputs",
                    )
                    for counts, keys in ((old, before), (new, after)):
                        counts.update(
                            "lexer"
                            if k.startswith(("rustc_lexer::", "<rustc_lexer::"))
                            else "other"
                            for k in keys - ref
                        )
                check(
                    old == dict(lexer=26, other=39) and new == dict(lexer=7, other=36),
                    "remaining keys",
                )
    return dict(
        before=old,
        after=new,
        inline_us=durations,
        missing_combined=34,
        missing_standalone=0,
    )


if __name__ == "__main__":
    small, medium, large, package, artifacts, inline = map(Path, sys.argv[1:])
    print(
        json.dumps(
            dict(
                throughput=throughput.audit([small, medium, large]),
                cargo=real(package, artifacts),
                specializations=inline_screen(inline),
            ),
            indent=2,
        )
    )
