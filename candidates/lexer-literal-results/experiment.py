"""Measure the raw lexer graph and exercise its public single-literal APIs."""

from pathlib import Path
import runpy
import secrets
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
escapes = SimpleNamespace(
    **runpy.run_path(str(HERE.parent / "lexer-escapes/experiment.py"))
)
flow, raw = escapes.flow, escapes.raw
OUT = raw.ROOT / "runs/lexer-literal-results"
CHAR = "unescape::unescape_char"
BYTE = "unescape::unescape_byte"
CAST = "unescape::byte_from_char"
CLOSURE = "::{closure#0}"
OFFSET = "literal_text.len() - chars.as_str().len()"


def source(root, case):
    folder = escapes.source(root, case)
    if case == "edit":
        file = folder / "src/unescape.rs"
        text = file.read_text()
        raw.require(text.count(OFFSET) == 2, OFFSET)
        # Different edits make accidental sharing of the two closures observable.
        for shift in (secrets.choice("1234"), secrets.choice("5678")):
            needle = OFFSET + ", err)"
            raw.require(needle in text, needle)
            text = text.replace(needle, OFFSET + " + " + shift + ", err)", 1)
        file.write_text(text)
    return folder


def compile_source(folder, case, *, output=OUT, methods=(), extra_generated=0):
    row = escapes.compile_source(
        folder,
        case,
        output=output,
        extra_generated=extra_generated,
        methods=(CHAR, BYTE, CAST, CHAR + CLOSURE, BYTE + CLOSURE, *methods),
    )
    calls = row["calls"]
    raw.require(
        calls[CHAR] == [escapes.SINGLE, CHAR + CLOSURE]
        and calls[BYTE] == [escapes.SINGLE, CAST, BYTE + CLOSURE]
        and not calls[CAST],
        calls,
    )
    row["additional_roots"] = [CHAR, BYTE]
    return row


def compare(folder, row, xid, *, string_probe=""):
    if folder.name == "broken":
        return escapes.compare(folder, row, xid)
    probe = (
        (HERE / "probe.rs")
        .read_text()
        .replace("SYMBOL_char", row["bindings"][CHAR])
        .replace("SYMBOL_byte", row["bindings"][BYTE])
    )
    if string_probe:
        entry = "fn check_literals() {"
        raw.require(probe.count(entry) == 1, entry)
        probe = (
            probe.replace(entry, entry + "\n    check_strings();") + "\n" + string_probe
        )
    fixtures = escapes.compare(folder, row, xid, literal_probe=probe)
    calls, char, byte = map(int, (folder / "literal.report").read_text().split())
    raw.require(
        calls >= 64
        and (
            (char, byte) == (0, 0)
            if folder.name == "original"
            else 1 <= char <= 4 and 5 <= byte <= 8
        ),
        (calls, char, byte),
    )
    row["literals"] = dict(calls=calls, char_offset=char, byte_offset=byte)
    print(folder.name, row["literals"])
    return fixtures


if __name__ == "__main__":
    flow.main(
        output=OUT,
        prepare=source,
        compile_source=compile_source,
        oracle=compare,
        changes=escapes.iterator.streams.fixture_changes,
        expected_changes=("punctuation", "numbers"),
    )
