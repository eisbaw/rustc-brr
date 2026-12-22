"""Replay the two independent screens. Only data in the archived runs is used."""

import argparse
import hashlib
import json
from pathlib import Path
import runpy
from statistics import median
import struct
import sys

import cold
from cold import check, digest, read, reject

prior = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "lexer-audit/replay.py")
)
units = prior["UNITS"]


def attempts(root, report):
    yield from prior["attempts"](report)
    for mode in prior["MODES"]:
        base = "leaf-base-" + mode
        yield report["leaf_base"][mode], mode, base, base, "base", units
        for key, prefix in (
            ("change", "consumer-"),
            ("fresh", "clean-consumer-"),
            ("restore", "undo-consumer-"),
        ):
            row = report["leaf"][mode][key].copy()
            if key != "restore":
                for field in ("archive", "metadata", "source"):
                    row.pop(field)
            tag = prefix + mode
            yield (
                row,
                mode,
                tag,
                tag if key == "fresh" else base,
                key,
                units if key == "fresh" else {"compiler"},
            )
        tag = "memory-" + mode
        # A separate, fresh pool per memory capture, excluded from all timing pairs.
        yield (
            read(root / "attempts" / tag / "sample.json"),
            mode,
            tag,
            tag,
            "cold",
            units,
        )


def archive(row):
    q = row["receipt"]
    check(row["import"] == {k: q[k] for k in ("archive", "metadata")}, "wrong import")


def target_archive(d, args):
    events = [json.loads(s) for s in (d / "cargo.out").read_text().splitlines()]
    (path,) = [
        p
        for event in events
        if event["reason"] == "compiler-artifact"
        and event["target"]["name"] == "rustc_lexer"
        for p in event["filenames"]
        if p.endswith(".rlib")
    ]
    check(
        Path(path).name.startswith("librustc_lexer-")
        and [s for s in args if s.startswith("rustc_lexer=")]
        == ["rustc_lexer=" + path],
        "extern archive",
    )


def check_receipt(folder, row):
    q = row["receipt"]
    extra = q["encode"]["extra"]
    check(extra["RUSTC_GPU_INTERN"] == extra["RUSTC_GPU_EXPORT"] == "1", "export mode")
    if "published_ns" not in q:
        return
    archive(row)
    data = (folder / "native.o").read_bytes()
    end, magic = struct.unpack_from("<I4s", data, len(data) - 8)
    check(
        end == q["elf_bytes"]
        and magic == b"LRM1"
        and data[:4] == b"\x7fELF"
        and hashlib.sha256(data[:end]).hexdigest() == q["elf"],
        "ELF prefix",
    )
    log = (folder / "encode.err").read_text()
    check(
        "GPU LRM1 admitted=35 scalar=9 allocations=53 " in log
        and "phases=Initial,PostCleanup,Optimized required=0 promotions=0 mentions=148 guards=0"
        in log,
        "publication",
    )


def verify_memory(root, stats):
    samples = read(root / "attempts" / stats["tag"] / "memory.json")
    check(len(samples) == stats["samples"] and samples, "memory sample count")
    for key in ("Pss", "Rss"):
        observed = []
        for sample in samples:
            check(
                stats["begin_ns"]
                <= sample["start_ns"]
                <= sample["end_ns"]
                <= stats["end_ns"],
                "memory window",
            )
            observed.append(sum(p[key] for p in sample["processes"].values()))
        check(max(observed) == stats["peak_" + key.lower() + "_kib"], "memory peak")


def cargo(root):
    r, info = read(root / "results.json"), read(root / "identity.json")
    checkout = r["checkout"]
    check(
        checkout["pristine"]
        and checkout["parent"] == info["parent_revision"]
        and all(info[k] == v for k, v in checkout["pin"].items())
        and checkout["fork"]
        == info["candidate"]["revision"]
        == info["fork"]["revision"]
        and info["candidate"]["source_sha256"] == info["fork"]["sha256"]
        and r["config"]["stock"] == info["rustc"]
        and r["config"]["fork"] == info["candidate"]["rustc"]
        and r["config"]["sysroot"] == str(Path(info["rustc"]).parents[1])
        and digest(root / "core.out") == r["config"]["schema"] == r["schema"],
        "compiler or inventory",
    )
    original = Path(info["workers"]["gpu"]["cmd"][-1]).parents[1]
    summary = prior["summary"]["summarize"](r)
    for phase in ("steady", "cold"):
        for row in summary[phase].values():
            row["reached_10x"] = sum(x["speedup_vs_stock"] >= 10 for x in row["pairs"])
    check(summary == r["summary"], "summary drift")
    prior["transitions"](r)
    rows, tags = {}, set()
    for row, mode, tag, target, step, built in attempts(root, r):
        check(row["mode"] == mode and row["tag"] == tag and tag not in tags, "attempt")
        tags.add(tag)
        d = root / "attempts" / tag
        prior["cargo"](d, original / "targets" / target, row, step, built)
        if mode in prior["NATIVE"]:
            cfg = read(d / "config.json")
            check(
                all(
                    cfg[k] == r["config"][k]
                    for k in (
                        "stock",
                        "fork",
                        "sysroot",
                        "dep",
                        "schema",
                        "pin",
                        "original_mir",
                    )
                )
                and all(
                    read(f)["command"][0] == info["rustc"] for f in d.glob("*.dispatch")
                ),
                "driver pin",
            )
        if "receipt" in row:
            rows[tag] = row, step
            check_receipt(d, row)
        if "compiler" in row["dispatch"]:
            args = read(d / "compiler.dispatch")["command"]
            target_archive(d, args)
            (ref,) = [
                Path(s.split("=", 1)[1]) for s in args if s.startswith("rustc_lexer=")
            ]
            check(
                ref.parent == original / "targets" / target / "release/deps"
                and ref.suffix == ".rlib"
                and args[0] == info["rustc"],
                "target crossed",
            )
    check(tags == {p.name for p in (root / "attempts").iterdir()}, "attempt coverage")
    services = prior["services"](root, original, r, rows)
    check(
        services["requests"] == r["native_requests"] and r["noop_requests"] == 0,
        "request count",
    )
    for m in prior["MODES"]:
        leaf = r["leaf"][m]
        check(
            leaf["change"]["binary"]
            == leaf["fresh"]["binary"]
            != leaf["restore"]["binary"]
            == r["leaf_base"][m]["binary"],
            "leaf edit",
        )
        verify_memory(root, r["memory"][m])
    controls = prior["negative"](r, root, original, rows)
    sample = r["steady"][1]["typed-gpu"]
    directory = root / "attempts" / sample["tag"]
    args = read(directory / "compiler.dispatch")["command"]
    (alt,) = [s.split("=", 1)[1] for s in args if s.startswith("bench_input=")]
    crossed = [
        "rustc_lexer=" + alt if s.startswith("rustc_lexer=") else s for s in args
    ]
    controls.append(reject("extern archive", target_archive, directory, crossed))
    controls.append(
        reject(
            "wrong import",
            archive,
            dict(sample, **{"import": r["edits"]["edit"]["typed-gpu"]["import"]}),
        )
    )
    bounds = {}
    for policy in ("typed", "resolved"):
        mode = policy + "-gpu"
        pairs = summary["steady"][mode]["pairs"]
        bounds[mode] = dict(
            ideal_without_service=median(p["ideal_no_service_speedup"] for p in pairs),
            compute_fraction=median(p["compute_wall_fraction"] for p in pairs),
            client_through_exit_ms=median(
                p["consumer_dispatch_to_end_ms"] for p in pairs
            ),
            budget_10x_ms=median(p["target_ms"] / 5 for p in pairs),
        )
    return dict(
        checkout=checkout["parent"],
        builds=len(tags),
        services=services,
        controls=controls,
        bounds=bounds,
    )


def instances(root):
    report = read(root / "original-instances.json")
    (exports,) = root.glob("exports-*/results.json")
    record = read(exports)
    measured = read(root / "measurements.json")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lexer-instances"))
    import occurrences

    parse = runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "lexer-instances/instances.py")
    )
    result = {}
    for case in ("original", "edited"):
        trial = report[case]
        check(trial["typed"] == trial["resolved"], "entry mismatch")
        row = trial["typed"]
        sites = row["occurrences"]["sites"]
        stock = {(s["owner"], s["stock"]): s["text"].encode() for s in sites}
        expected = {(s["owner"], s["imported"]): s["text"].encode() for s in sites}
        check(
            len(stock) == len(expected) == 54
            and stock == occurrences.roots(root / case),
            "stock allocation locations",
        )
        for policy in ("typed", "resolved"):
            check(
                digest(root / case / policy / "gpu.o")
                == measured[case][policy]["gpu"]["sha"],
                "device packet",
            )
            observed = occurrences.roots(exports.parent / case / policy / "link")
            occurrences.require_sites(expected, observed)
            occurrences.exchange_control(expected, observed)
        check(
            len(row["occurrences"]["sites"]) == 54
            and row["occurrences"]["rejected_imported_exchange"],
            "allocation sites",
        )
        for tag in ("multi", "novel"):
            proof = row[tag]
            old, new = proof["stock_lexer"], proof["emitted_lexer"]
            for policy in ("typed", "resolved"):
                base = exports.parent / case / policy / "link"
                clients = record[case][policy]["clients"]
                hashes = clients[tag]["specializations"]["outputs_sha256"]
                for kind, folder, keys in (
                    ("stock", root / case, old),
                    ("actual", base, new),
                ):
                    mono = folder / (tag + "-verbose.out")
                    ir = folder / (tag + ".ll")
                    manifest = read(folder / (tag + "-verbose.json"))
                    check(
                        manifest["outputs_sha256"]
                        == hashes[kind]
                        == {mono.name: digest(mono), ir.name: digest(ir)},
                        "diagnostic identity",
                    )
                    found = parse["mono"](mono)
                    check(
                        {
                            s
                            for s in found
                            if s.startswith(("rustc_lexer::", "<rustc_lexer::"))
                        }
                        == keys.keys(),
                        "different instance keys",
                    )
                check(
                    digest(base / (tag + ".out"))
                    == clients[tag]["stream"]
                    == digest(root / case / (tag + ".out")),
                    "consumer behavior",
                )
            check(
                old.items() <= new.items()
                and proof["stale_rejected"]
                and proof["rejected_swap"],
                "original identity",
            )
            result[case + "-" + tag] = dict(
                original=len(old),
                extra=len(new) - len(old),
                bindings=len(proof["bindings"]),
                removed=sum(n for _, _, n in proof["removed_calls"]),
                added=sum(n for _, _, n in proof["added_calls"]),
            )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "lexer", "package"):
        parser.add_argument(name, type=Path)
    opts = parser.parse_args()
    print(
        json.dumps(
            dict(
                source=cold.audit(opts.source),
                lexer=instances(opts.lexer),
                package=cargo(opts.package),
            ),
            indent=2,
        )
    )
