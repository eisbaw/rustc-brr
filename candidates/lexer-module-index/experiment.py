"""Pair whole CUDA requests on the exact same source, including the terminal product."""

from pathlib import Path
import runpy
import shutil
from statistics import median
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
literals = SimpleNamespace(
    **runpy.run_path(str(HERE.parent / "lexer-literal-results/experiment.py"))
)
flow, raw = literals.flow, literals.raw
OUT = raw.ROOT / "runs/lexer-module-index"
# E-05110bb9, including diagnostics, graph, object and unused response capacity.
ORIGINAL = "12581da777e6733ec4444cd09f16388f81f1a6482db944e1bdb8563f77e88696"


def check_trace(trace):
    stages = [row["name"].split("(")[0] for row in trace]
    raw.require(
        stages.count("flow::indexModule") == 1
        and stages.index("flow::indexModule") < stages.index("flow::resolveCalls"),
        stages,
    )


def compile_source(
    folder,
    case,
    *,
    baseline=literals.OUT,
    output=OUT,
    labels=("scan", "index"),
    baseline_extra=12,
    check_baseline=None,
    compiler=literals.compile_source,
    original=ORIGINAL,
):
    control, candidate = labels
    digest = raw.sha((baseline / "gpu").read_bytes())
    row = compiler(folder, case, output=output)
    pairs = []
    for group in range(6 if case == "original" else 1):
        times = {}
        order = [(control, baseline), (candidate, output)]
        for label, worker in order[:: -1 if group % 2 else 1]:
            trial = folder / f"pair-{group}-{label}"
            shutil.copytree(folder / "src", trial / "src")
            times[label] = raw.launch(
                "parallel", trial, 16, output=worker, response=flow.SIZE
            )
            raw.require(
                raw.sha((trial / "parallel.bin").read_bytes()) == row["response"], trial
            )
        pairs.append(
            dict(
                times=times,
                order=list(times),
                saved=1 - times[candidate]["median_ns"] / times[control]["median_ns"],
            )
        )
    row["pairs"] = pairs
    if case == "original":
        raw.require(row["response"] == original, "original response drift")
        row["paired_savings"] = median(pair["saved"] for pair in pairs)
        row["paired_us"] = {
            label: median(p["times"][label]["median_ns"] for p in pairs) / 1000
            for label in labels
        }
        print("paired", row["paired_us"], row["paired_savings"])
        root = folder.parent / control
        shutil.copytree(folder / "src", root / "original/src")
        shutil.copyfile(folder / "cpu-indexed.bin", root / "original/cpu-indexed.bin")
        row[control + "_trace"] = raw.profile(
            root,
            "parallel",
            output=baseline,
            response=flow.SIZE,
            extra=baseline_extra,
            reference="cpu-indexed",
        )
        if check_baseline:
            check_baseline(row[control + "_trace"])
    raw.require(
        raw.sha((baseline / "gpu").read_bytes()) == digest, "control worker changed"
    )
    row[control + "_worker"] = digest
    return row


if __name__ == "__main__":
    flow.main(
        output=OUT,
        prepare=literals.source,
        compile_source=compile_source,
        oracle=literals.compare,
        changes=literals.escapes.iterator.streams.fixture_changes,
        trace_extra=13,
        check_trace=check_trace,
        expected_changes=("punctuation", "numbers"),
    )
