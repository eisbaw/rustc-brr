"""Verify early CUDA name lookup against typed sequential lookup on the same input."""

import json
from pathlib import Path
import re
import runpy
import secrets
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
arms = SimpleNamespace(
    **runpy.run_path(str(HERE.parent / "lexer-match-arms/experiment.py"))
)
shared = arms.shared
flow, raw = shared.flow, shared.raw
OUT = raw.ROOT / "runs" / HERE.name


def source(root, case):
    folder = shared.parity.source(root, case)
    if case == "edit":
        # Exercise both re-binding in the hex arm and mutation in the Unicode arm.
        name = "fresh_" + secrets.token_hex(4)
        lib = folder / "src/lib.rs"
        text = lib.read_text()
        raw.require(text.count("first_char") == 2, lib)
        lib.write_text(text.replace("first_char", name))
        scan = folder / "src/unescape.rs"
        text = scan.read_text()
        start = text.index("fn scan_escape(")
        end = text.index("fn unescape_char_or_byte(", start)
        changed, count = re.subn(r"\bvalue\b", name, text[start:end])
        raw.require(count >= 8, scan)
        scan.write_text(text[:start] + changed + text[end:])
    return folder


def check_trace(trace):
    shared.check_trace(trace)
    names = [s["name"].split("(")[0] for s in trace]
    raw.require(names[-5:-3] == ["flow::resolveCalls", "flow::bindingSlots"], names)


def compile_source(folder, case):
    row = shared.strings.warp.index.compile_source(
        folder,
        case,
        baseline=shared.OUT,
        output=OUT,
        labels=("ordered", "slots"),
        baseline_extra=13,
        check_baseline=shared.check_trace,
        compiler=shared.compiler,
        original=shared.previous.ORIGINAL,
    )
    if case == "original":
        row["cycles"] = shared.diagnose(folder, OUT, row)
        row["unbound"] = arms.invalid_advance_token(
            folder, OUT, "unbound", "let first_char =", "let missing_local ="
        )
    return row


def compare(folder, row, xid):
    if folder.name == "original":
        result = shared.parity.stock_library(folder.parent / "unbound", xid, fail=True)
        codes = [
            (json.loads(line).get("code") or {}).get("code")
            for line in result.stderr.splitlines()
        ]
        raw.require("E0425" in codes, codes)
        row["stock_unbound"] = "E0425"
    return shared.parity.compare(folder, row, xid)


if __name__ == "__main__":
    flow.main(
        output=OUT,
        prepare=source,
        compile_source=compile_source,
        oracle=compare,
        changes=shared.strings.literals.escapes.iterator.streams.fixture_changes,
        trace_extra=14,
        check_trace=check_trace,
        expected_changes=("punctuation", "numbers"),
    )
