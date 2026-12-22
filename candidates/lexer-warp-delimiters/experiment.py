"""Compare serial and warp searches inside the full resident source compiler."""

from pathlib import Path
import runpy
import shutil
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
strings = SimpleNamespace(
    **runpy.run_path(str(HERE.parent / "lexer-string-callbacks/experiment.py"))
)
flow, raw = strings.literals.flow, strings.raw
OUT = raw.ROOT / "runs" / HERE.name
# E-e852501e. Includes all 74 bodies, unused capacity and native text.
ORIGINAL = "cc47c70555444e4e4dddcd31fcbaa0790a855761e9a6c969691a6ad1a9b30a35"


def check_trace(trace, expected="syntax::pairWarps"):
    strings.warp.check_trace(trace)
    (pair,) = [k for k in trace if k["name"].startswith("syntax::pair")]
    raw.require(pair["name"].split("(")[0] == expected, pair)
    print(expected, pair["median_ns"])


def malformed(folder):
    results = {}
    for label, suffix, prefix in (
        ("mismatch", "([)]", ""),
        ("cross-file", "{", "}"),
        ("unclosed", "{" + " a" * 2100, ""),
        ("underflow", "]", ""),
    ):
        dest = folder.parent / label
        shutil.copytree(folder / "src", dest / "src")
        lib, cursor = dest / "src/lib.rs", dest / "src/cursor.rs"
        offset = lib.stat().st_size
        lib.write_bytes(lib.read_bytes() + suffix.encode())
        cursor.write_bytes(prefix.encode() + cursor.read_bytes())
        # Compare with the non-indexed CPU scanner and the original tiled GPU.
        raw.launch("cpu", dest, 2, output=OUT, response=flow.SIZE)
        expected = (dest / "cpu.bin").read_bytes()
        for worker in (strings.OUT, OUT):
            trial = dest / worker.name
            shutil.copytree(dest / "src", trial / "src")
            raw.launch("parallel", trial, 3, output=worker, response=flow.SIZE)
            raw.require((trial / "parallel.bin").read_bytes() == expected, trial)
        product = flow.graph.decode(raw, dest, "cpu")
        raw.require(
            product["error"] == dict(reason=2, file="lib.rs", offset=offset),
            product["error"],
        )
        results[label] = product["error"]
    return results


def compile_source(folder, case):
    row = strings.warp.index.compile_source(
        folder,
        case,
        baseline=strings.OUT,
        output=OUT,
        labels=("tiles", "warps"),
        baseline_extra=13,
        check_baseline=lambda trace: check_trace(trace, "syntax::pairTiles"),
        compiler=strings.compile_source,
        original=ORIGINAL,
    )
    if case == "original":
        row["malformed"] = malformed(folder)
    return row


if __name__ == "__main__":
    flow.main(
        output=OUT,
        prepare=strings.source,
        compile_source=compile_source,
        oracle=strings.compare,
        changes=strings.literals.escapes.iterator.streams.fixture_changes,
        trace_extra=13,
        check_trace=check_trace,
        expected_changes=("punctuation", "numbers"),
    )
