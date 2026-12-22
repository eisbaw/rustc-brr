"""Compile the original move closure and verify indirect calls and slice state."""

from pathlib import Path
import re
import runpy
import secrets
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-streams"))
streams = SimpleNamespace(
    **runpy.run_path(str(HERE.parent / "lexer-streams/experiment.py"))
)
flow, raw = streams.flow, streams.raw
OUT = raw.ROOT / "runs/lexer-iterator-source"
CLOSURE = "tokenize::{closure#0}"
EXTRA = ("tokenize", CLOSURE)


def source(root, case):
    folder = streams.source(root, case)
    if case == "edit":
        file = folder / "src/lib.rs"
        text = file.read_text()
        start = text.index("pub fn tokenize(")
        end = text.index("\n}", start)
        fn = text[start:end]
        guard = "if input.is_empty()"
        raw.require(fn.count(guard) == 1, fn)
        fn = fn.replace(
            guard, guard + " || input.len() == " + secrets.choice("3456789")
        )
        for binding in ("input", "token"):
            fn = re.sub(
                r"\b" + binding + r"\b", binding + "_" + secrets.token_hex(4), fn
            )
        file.write_text(text[:start] + fn + text[end:])
    return folder


def compile_source(folder, case):
    row = flow.compile_case(
        folder,
        case,
        output=OUT,
        methods=streams.METHODS | set(EXTRA),
        dependents=streams.DEPENDENTS + EXTRA,
    )
    if case != "broken":
        raw.require(
            row["calls"]["tokenize"] == [CLOSURE]
            and row["calls"][CLOSURE] == ["first_token"],
            row["calls"],
        )
    return row


def compare(folder, row, xid, *, extra_probe=None):
    if folder.name == "broken":
        return streams.compare(folder, row, xid)
    code = (
        (HERE / "iterator.rs")
        .read_text()
        .replace("SYMBOL_factory", row["bindings"]["tokenize"])
        .replace("SYMBOL_closure", row["bindings"][CLOSURE])
    )
    if extra_probe:
        code += '\n#[path="extra_probe.rs"] mod extra_probe;\n'
        (folder / "extra_probe.rs").write_text(extra_probe)
    fixtures = streams.compare(
        folder, row, xid, iterator=code, extra_probe=bool(extra_probe)
    )
    label, total, steps, tail = (folder / "calls.err").read_text().split()
    raw.require(
        label == "iterator" and int(total) > 7000 and int(steps) + int(tail) == 17,
        folder,
    )
    source = (folder / "src/lib.rs").read_text()
    guards = re.findall(
        r"\.len\(\) == (\d+) \{",
        source[source.index("pub fn tokenize(") :].split("\n}", 1)[0],
    )
    raw.require(guards == ([] if folder.name == "original" else [tail]), guards)
    raw.require(
        int(tail) == 0 if folder.name == "original" else 3 <= int(tail) <= 9, tail
    )
    row["iterator"] = dict(
        interleaved=int(total), steps=int(steps), unconsumed=int(tail)
    )
    print(folder.name, row["iterator"])
    return fixtures


if __name__ == "__main__":
    flow.main(
        output=OUT,
        prepare=source,
        compile_source=compile_source,
        oracle=compare,
        changes=streams.fixture_changes,
        expected_changes=("punctuation", "numbers"),
    )
