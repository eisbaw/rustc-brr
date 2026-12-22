"""Cross-check pristine CPU profiles against matched native artifacts and CUDA launches."""

from collections import Counter
import json
from pathlib import Path
import sys
from statistics import median

import lexer_image as linked
from lexer_image import check, digest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "graph-bulk"))
import verify
import critical
import audit

sys.path[:0] = [
    str(Path(__file__).resolve().parents[1] / d)
    for d in ("coverage-model", "source-confirmation")
]
import segmentation  # noqa: E402

HERE = Path(__file__).resolve().parent
read = verify.read
LEX = "rustc_lexer"
GPU = "gpu-dataflow"
CPU = "cpu-indexed"


def profile(stock, root, r):
    a = read(stock / "identity.json")
    b = read(root / "identity.json")
    check(a["affinity"] == r["affinity"] == [5, 6, 7, 8, 15, 16, 17, 18], "affinity")
    for k in (
        "revision",
        "cargo",
        "corpus_sha256",
        "source_sha256",
        "sysroot_sha256",
        "rustc_sha256",
        "host",
        "gpu",
    ):
        check(a[k] == b[k], k)
    cpu = read(stock / "results.json")["packages"]["compiler"]
    check(
        cpu["profile"]["command"] == r["command"] + ["--timings", "--verbose"],
        "Cargo command",
    )
    check(
        {
            d.name: {p.name: digest(p.read_bytes()) for p in d.glob("*.rs")}
            for d in (stock / "raw").iterdir()
        }
        == r["original_sources"],
        "stock sources",
    )
    check(
        (stock / "finished.json").is_file() and cpu["profile"]["exit"] == 0,
        "unfinished profile",
    )
    # Rebuild nested interval unions and the dependency replay directly
    # from the pinned crox events instead of trusting reported rankings.
    timeline = read(stock / "compiler-stock/timeline.json")
    segmentation.segment(stock, "compiler", timeline, ("unicode_xid", LEX))
    check(
        timeline["saved_us"] == cpu["saved_us"] and timeline["units"] == cpu["units"],
        "changed CPU ranking",
    )
    (hot,) = [u for u in cpu["units"] if u["crate"] == LEX]
    check(
        hot["inclusive_union_us"]["llvm"] > hot["inclusive_union_us"]["semantic"]
        and hot["inclusive_union_us"]["llvm"]
        > max(
            u["inclusive_union_us"]["llvm"] for u in cpu["units"] if u["crate"] != LEX
        ),
        "reassess dominant CPU stage",
    )
    stock_events = read(stock / "compiler-stock/chrome_profiler.json")
    path = root / "cpu-events"
    native = read(path / "chrome_profiler.json")
    (target,) = read(path / "receipt.json")["targets"]
    verify.verify_slots(root / target["tag"], dict(targets=[target]))
    counts = {}
    stock_pids = set()
    live_pids = set()
    for u in cpu["units"]:
        key = u["crate"]
        check(
            u["profile"]["opt_level"] == "3"
            and u["pid"] not in stock_pids
            and key not in counts,
            key,
        )
        check(
            [
                e["args"]["name"]
                for e in stock_events
                if e["pid"] == u["pid"] and e["name"] == "process_name"
            ]
            == [key],
            key,
        )
        receipt = read(root / "attempts" / target["tag"] / (key + ".json"))
        check(
            receipt["native"]["starts"] == target["units"][key]["starts"]
            and {Path(k).name: v for k, v in receipt["sources"].items()}
            == r["original_sources"][key],
            key,
        )
        (start,) = target["units"][key]["starts"]
        pid = start["pid"]
        check(pid not in live_pids, pid)
        stock_pids.add(u["pid"])
        live_pids.add(pid)
        (raw,) = path.glob(f"{key}-*.mm_profdata")
        check(int(raw.stem.rsplit("-", 1)[1]) == pid and raw.stat().st_size > 0, key)
        src = Counter(
            e["name"] for e in stock_events if e["pid"] == u["pid"] and e["ph"] == "X"
        )
        dst = Counter(e["name"] for e in native if e["pid"] == pid and e["ph"] == "X")
        check(
            src["LLVM_module_codegen_emit_obj"]
            and dst
            and not any(k.startswith("LLVM_") for k in dst)
            and r["host_events"][key] == dict(pid=pid, counts=dst),
            key,
        )
        if key == LEX:
            check(
                dst["generate_crate_metadata"] and dst["hir_owner"],
                "missing host events",
            )
            for q in ("mir_borrowck", "typeck_root", "mir_built", "thir_body"):
                check(src[q] and not dst[q], q)
        counts[key] = {
            k: [src[k], dst[k]]
            for k in (
                "LLVM_module_codegen_emit_obj",
                "typeck_root",
                "mir_borrowck",
                "optimized_mir",
                "generate_crate_metadata",
            )
        }
    check(set(counts) == set(critical.PARENTS), "incomplete host")
    return target, counts


def rejected(root, r):
    for fault, code in (("missing", 476), ("late", 431)):
        name = "gpu-fault-" + fault
        folder = root / "attempts" / name
        answer = read(folder / "worker.out")
        record = r["rejected"][fault]
        nonce = record["nonce"]
        check(
            record["code"] == 101
            and record["error"] == answer["error"] == code
            and answer["cohort"]["nonce"] == nonce
            and not answer["output_bytes"],
            name,
        )
        check(
            f"lexer_fault nonce={nonce} name={fault}"
            in (root / name / "stderr").read_text(),
            name,
        )
        (event,) = [
            dict(s.split("=", 1) for s in line.split()[1:])
            for line in (root / name / "service.log").read_text().splitlines()
            if line.startswith("library ")
        ]
        check(
            event["nonce"] == str(nonce)
            and event["tag"] == name
            and event["status"] == "1",
            name,
        )
        release = root / "targets" / name / "release"
        check(
            "could not compile `rustc_lexer`" in (folder / "cargo.err").read_text()
            and not (folder / "native.o").exists()
            and not (release / "compiler").exists()
            and not list((release / "deps").glob("librustc_lexer*")),
            name,
        )


def inspect(stock, root):
    r = read(root / "results.json")
    check(
        r["driver"] == digest((HERE / "run.py").read_bytes())
        and r["selector"] == "graph-activity"
        and r["checkout"]["pristine"]
        and r["checkout"]["parent"] == "c7b844e03c5c06749c4864e0dc4c595a8dcb7726",
        "driver",
    )
    profile_target, counts = profile(stock, root, r)
    check(
        read(root / "profile.json") == r["host_events"]
        and read(root / "rejected.json") == r["rejected"],
        "changed diagnostic",
    )
    keys, summary = verify.flow["cohort"].session.queries.read(
        root / "attempts" / profile_target["tag"], True
    )
    check(
        summary == profile_target["query_audit"]
        and sorted([q, k, n] for (q, k), n in keys.items()) == r["provider_keys"],
        "changed query trace",
    )
    rejected(root, r)
    ref = linked.verify_product(root, profile_target)
    flags = {}
    seen = set()
    report = dict(counts=counts, linked=ref)
    for n in (1, 8):
        key = f"{n}-{GPU}"
        row = r["traces"][key]
        trace = verify.verify_trace(root, r, key, row)
        label = "trace-" + key
        groups = r[f"warm-{n}"]
        check(
            len(groups) == 5 and all(set(g) == {"stock", CPU, GPU} for g in groups), key
        )
        summary = critical.summary(groups[1:])
        check(
            summary == r[f"warm-{n}-summary"],
            "changed timing summary",
        )
        for i, group in enumerate(groups):
            for mode, s in group.items():
                audit.trial(root, r, f"warm-{n}-{i}-{mode}", mode, n, s, seen, flags)
                if mode != "stock":
                    check(
                        all(
                            t["binary"] == profile_target["binary"]
                            and t["units"][LEX]["product"]["object"]
                            == profile_target["units"][LEX]["product"]["object"]
                            for t in s["targets"]
                        ),
                        key,
                    )
        pin = r["tools"]["variants"][GPU]
        service = r["services"][label]
        check(
            service["command"]
            == [
                "nsys",
                "profile",
                "--trace=cuda",
                "--sample=none",
                "--cpuctxsw=none",
                "--export=sqlite",
                "-o",
                "device",
                pin["worker"],
                "--serve",
                "2" if n == 1 else "4",
                "live",
            ]
            and service["stats"] == read(root / label / "stats.json"),
            label,
        )
        # verify_trace replays the Nsight-wrapped service and checks slots.
        events = {}
        for line in (root / label / "service.log").read_text().splitlines():
            if line.startswith(("request ", "library ")):
                event = dict(token.split("=", 1) for token in line.split()[1:])
                nonce = int(event["nonce"])
                check(nonce not in events, nonce)
                events[nonce] = event
        for t in row["sample"]["targets"]:
            for unit in critical.PARENTS:
                audit.receipt(
                    root / "attempts" / t["tag"],
                    t,
                    unit,
                    events,
                    seen,
                    r["original_sources"],
                    flags,
                )
            check(
                t["binary"] == profile_target["binary"]
                and linked.verify_product(root, t) == ref,
                t["tag"],
            )
        check(not events, key)
        sample = row["sample"]
        starts = (
            sample["charge_start_ns"]
            if n > 1
            else sample["targets"][0]["charge_start_ns"]
        )
        end = max(t["cargo_exit_ns"] for t in sample["targets"])
        check(
            end - starts == sample["through_cargo_ns"]
            and trace["kernel_ns"] <= end - starts,
            "trace clock",
        )
        trace["instrumented_wall_ns"] = end - starts
        trace["kernel_share"] = trace["kernel_ns"] / trace["instrumented_wall_ns"]
        # Pressure invalidates the entire width's paired wall and runtime
        # estimates. Keep checking independent diagnostic runs and artifacts.
        if not summary["low_pressure"]:
            report[n] = dict(
                trace=trace,
                timing="rejected",
                full_psi_us={k: v["full_psi_us"] for k, v in summary["modes"].items()},
                limit_us=critical.MAX_FULL_US,
            )
            continue
        report[n] = dict(
            timing="admitted",
            trace=trace,
            ms={k: v["wall_ms"] for k, v in summary["modes"].items()},
            runtime=summary["modes"][GPU]["runtime_ratio"],
            gpu_wins=sum(
                g[GPU]["through_cargo_ns"] < g[CPU]["through_cargo_ns"]
                for g in groups[1:]
            ),
            host_ms={
                k: median(
                    g[GPU]["targets"][0]["host"]["phases_ns"][k] for g in groups[1:]
                )
                / 1e6
                for k in groups[1][GPU]["targets"][0]["host"]["phases_ns"]
            }
            if n == 1
            else None,
        )
    return report


if __name__ == "__main__":
    result = inspect(Path(sys.argv[1]), Path(sys.argv[2]))
    print(json.dumps(result, indent=2))
    if any(result[n]["timing"] != "admitted" for n in (1, 8)):
        raise SystemExit("memory pressure exceeded the paired timing limit")
