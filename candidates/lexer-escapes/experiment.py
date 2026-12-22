"""Time the source graph before obtaining independent stock compiler results."""

import json
from pathlib import Path
import runpy
import secrets
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
iterator = SimpleNamespace(
    **runpy.run_path(str(HERE.parent / "lexer-iterator-source/experiment.py"))
)
flow, raw = iterator.flow, iterator.raw
OUT = raw.ROOT / "runs/lexer-escapes"
SCAN = "unescape::scan_escape"
SINGLE = "unescape::unescape_char_or_byte"
CLOSURE = SCAN + "::{closure#0}"


def source(root, case):
    folder = iterator.source(root, case)
    if case == "edit":
        f = folder / "src/unescape.rs"
        text = f.read_text()
        branch = r"'n' => '\n',"
        error = "EscapeError::LoneSurrogateUnicodeEscape"
        raw.require(text.count(branch) == text.count(error) == 1, case)
        text = text.replace(branch, "'n' => '" + secrets.choice("JKLM") + "',")
        text = text.replace(error, "EscapeError::InvalidEscape")
        f.write_text(text)
    return folder


def compile_source(folder, case, *, output=OUT, methods=(), extra_generated=0):
    row = flow.compile_case(
        folder,
        case,
        output=output,
        extra_generated=extra_generated,
        methods=iterator.streams.METHODS
        | set(iterator.EXTRA)
        | {SCAN, SINGLE, CLOSURE}
        | set(methods),
        dependents=iterator.streams.DEPENDENTS + iterator.EXTRA,
    )
    raw.require(
        row["calls"][SINGLE] == [SCAN] and CLOSURE in row["calls"][SCAN], row["calls"]
    )
    row["additional_roots"] = [SINGLE]
    return row


def compare(folder, row, xid, *, literal_probe=""):
    if folder.name == "broken":
        return iterator.compare(folder, row, xid)
    src = folder / "src/unescape.rs"
    extra = (
        src.read_text()
        + "\n"
        + (HERE / "probe.rs")
        .read_text()
        .replace("SYMBOL_scan", row["bindings"][SCAN])
        .replace("SYMBOL_single", row["bindings"][SINGLE])
    )
    if literal_probe:
        entry = "pub fn run() {"
        raw.require(extra.count(entry) == 1, entry)
        extra = (
            extra.replace(entry, entry + "\n    check_literals();")
            + "\n"
            + literal_probe
        )
    fixtures = iterator.compare(folder, row, xid, extra_probe=extra)
    count, mapped, surrogate = map(int, (folder / "escape.report").read_text().split())
    raw.require(
        count >= 320
        and (
            mapped == 10 and surrogate == 16
            if folder.name == "original"
            else chr(mapped) in "JKLM" and surrogate == 3
        ),
        (count, mapped, surrogate),
    )
    row["escapes"] = dict(calls=count, newline=mapped, surrogate=surrogate)
    print(folder.name, row["escapes"])
    # The independent HIR and typed contracts are obtained only after both
    # native workers and their traces finish for all cases.
    product = json.loads((folder / "product.json").read_text())
    stock = raw.oracle.inventory(raw.control.RUSTC, folder / "src/lib.rs", xid, folder)
    row["owners"] = raw.compare(stock, product["owners"])
    thir = flow.graph.base.thir(folder, xid)
    flow.graph.contracts.compare(raw, folder, product, stock, thir)
    row["signatures"] = product["declarations"]
    return fixtures


if __name__ == "__main__":
    flow.main(
        output=OUT,
        prepare=source,
        compile_source=compile_source,
        oracle=compare,
        changes=iterator.streams.fixture_changes,
        expected_changes=("punctuation", "numbers"),
    )
