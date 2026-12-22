"""Measure the transitive dependency closure with one mask per source owner."""

from pathlib import Path
import runpy
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
index = SimpleNamespace(
    **runpy.run_path(str(HERE.parent / "lexer-module-index/experiment.py"))
)
literals, raw = index.literals, index.raw
OUT = raw.ROOT / "runs/lexer-warp-dependencies"


def check_trace(trace, *, masks=True):
    index.check_trace(trace)
    stages = [row["name"].split("(")[0] for row in trace]
    bodies = "flow::bodiesWithEdges" if masks else "flow::bodies"
    raw.require(stages[-3:] == [bodies, "graph::offsets", "flow::artifact"], stages)


def compile_source(folder, case):
    return index.compile_source(
        folder,
        case,
        baseline=index.OUT,
        output=OUT,
        labels=("index", "masks"),
        baseline_extra=13,
        check_baseline=lambda trace: check_trace(trace, masks=False),
    )


if __name__ == "__main__":
    index.flow.main(
        output=OUT,
        prepare=literals.source,
        compile_source=compile_source,
        oracle=literals.compare,
        changes=literals.escapes.iterator.streams.fixture_changes,
        trace_extra=13,
        check_trace=check_trace,
        expected_changes=("punctuation", "numbers"),
    )
