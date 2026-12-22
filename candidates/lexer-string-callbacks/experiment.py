"""Compile three lexer source files and exercise synchronous string callbacks."""

from pathlib import Path
import runpy
import secrets
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
warp = SimpleNamespace(
    **runpy.run_path(str(HERE.parent / "lexer-warp-dependencies/experiment.py"))
)
literals, raw = warp.literals, warp.raw
OUT = raw.ROOT / "runs/lexer-string-callbacks"
ENTRIES = tuple(
    "unescape::unescape_" + suffix
    for suffix in ("str", "byte_str", "raw_str", "raw_byte_str")
)
COOKED = "unescape::unescape_str_or_byte_str"
RAW = "unescape::unescape_raw_str_or_byte_str"
SKIP = COOKED + "::skip_ascii_whitespace"
CLOSURE = literals.CLOSURE


def source(root, case):
    folder = literals.source(root, case)
    if case == "edit":
        file = folder / "src/unescape.rs"
        text = file.read_text()
        # The edited predicate no longer discards spaces. Both cooked entries
        # must report the first byte after the escaped newline.
        changes = [
            ("b != b' ' &&", "b != b'" + secrets.choice("ABC") + "' &&", 1),
            (
                "Err(EscapeError::BareCarriageReturnInRawString)",
                "Err(EscapeError::InvalidEscape)",
                1,
            ),
        ]
        for before, after, count in changes:
            raw.require(text.count(before) == count, before)
            text = text.replace(before, after)
        for _ in range(2):
            name = "span_" + secrets.token_hex(4)
            before = "|range, char| {\n        callback(range,"
            raw.require(before in text, before)
            text = text.replace(
                before, "|" + name + ", char| {\n        callback(" + name + ",", 1
            )
        file.write_text(text)
    return folder


def compile_source(folder, case, *, output=OUT, extra_generated=0):
    row = literals.compile_source(
        folder,
        case,
        output=output,
        extra_generated=extra_generated,
        methods=(
            *ENTRIES,
            ENTRIES[1] + CLOSURE,
            ENTRIES[3] + CLOSURE,
            COOKED,
            RAW,
            SKIP,
        ),
    )
    calls = row["calls"]
    for i, entry in enumerate(ENTRIES):
        scanner = COOKED if i < 2 else RAW
        edges = [scanner]
        if i % 2:
            edges.insert(0, entry + CLOSURE)
            raw.require(calls[entry + CLOSURE] == [literals.CAST], entry)
        raw.require(calls[entry] == edges, entry)
    raw.require(
        SKIP in calls[COOKED]
        and calls[SKIP] == [SKIP + CLOSURE]
        and calls[COOKED].count(literals.escapes.SCAN) == 2,
        calls[COOKED],
    )
    row["additional_roots"].extend(ENTRIES)
    row["whole_module"] = case != "broken"
    return row


def compare(folder, row, xid, *, extra_generated=0):
    if folder.name == "broken":
        return literals.compare(folder, row, xid)
    code = (HERE / "probe.rs").read_text()
    for i, name in enumerate(ENTRIES):
        code = code.replace("SYMBOL_" + str(i), row["bindings"][name])
    results = literals.compare(folder, row, xid, string_probe=code)
    report = {}
    for line in (folder / "strings.report").read_text().splitlines():
        index, inputs, events, errors, offset, carriage = map(int, line.split())
        raw.require(
            index == len(report) < 4
            and inputs >= 35
            and events > inputs
            and 0 < errors < events,
            line,
        )
        edit = folder.name == "edit"
        if index < 2:
            raw.require(offset == (2 if edit else 3), line)
        else:
            raw.require(carriage == (3 if edit else 5), line)
        report[ENTRIES[index]] = dict(
            inputs=inputs,
            events=events,
            errors=errors,
            offset=offset,
            carriage=carriage,
        )
    raw.require(
        len(report) == 4
        and row["linked_module"]["owners"]
        == row["accepted"]
        == row["owners"]
        == 74 + extra_generated,
        folder,
    )
    row["strings"] = report
    print(folder.name, report, row["linked_module"])
    return results


if __name__ == "__main__":
    literals.flow.main(
        output=OUT,
        prepare=source,
        compile_source=compile_source,
        oracle=compare,
        changes=literals.escapes.iterator.streams.fixture_changes,
        trace_extra=13,
        check_trace=warp.check_trace,
        expected_changes=("punctuation", "numbers"),
    )
