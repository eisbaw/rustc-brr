"""Exercise the same CUDA object from scanner and private ABI probes."""

import json
from pathlib import Path
import re
import runpy
import secrets
import shutil
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
captures = SimpleNamespace(**runpy.run_path(str(HERE / "captures.py")))
strings = SimpleNamespace(
    **runpy.run_path(str(HERE.parent / "lexer-string-callbacks/experiment.py"))
)
flow = strings.literals.flow
graph, raw = flow.graph, strings.raw
TRAITS = ("Clone", "PartialEq", "Eq", "Ord", "PartialOrd", "Debug")


def source(root, case):
    folder = strings.source(root, case)
    if case == "edit":
        nonce = secrets.token_hex(4)
        with (folder / "src/lib.rs").open("a") as f:
            f.write(f"""
#[derive(Clone, Copy, PartialEq, Eq, Ord, PartialOrd, Debug)]
pub enum Fresh{nonce} {{
    Unit,
    Payload {{ item_{nonce}: u32, kind: Base, size: usize, active: bool }},
}}
""")
    return folder


def negatives(folder):
    name = "local_" + secrets.token_hex(4)
    call = "callback(range, char.map(byte_from_char))"
    init = "let mut chars = literal_text.chars();"
    for case, file, before, after in (
        (
            "loan",
            "unescape.rs",
            init,
            init
            + f" let {name} = &mut chars; let second = &mut chars; {name}.next(); second.next();",
        ),
        (
            "shared",
            "unescape.rs",
            init,
            init
            + f" let {name} = &chars; let second = &mut chars; {name}.as_str(); second.next();",
        ),
        (
            "obligation",
            "unescape.rs",
            "#[derive(Debug, Clone, Copy)]",
            "#[derive(Debug, Copy)]",
        ),
        ("import", "cursor.rs", "use std::str::Chars;", "use missing::str::Chars;"),
        (
            "escape",
            "lib.rs",
            None,
            f"\npub fn escaped_{name}()->&'static u32{{let {name}=7; &{name}}}\n",
        ),
        ("capture", "unescape.rs", call, "callback(range, literal_text)"),
        ("payload", "unescape.rs", call, "callback(range, char)"),
        (
            "bound",
            "unescape.rs",
            "Result<u8, EscapeError>",
            "Result<bool, EscapeError>",
        ),
    ):
        dest = folder.parent / case
        shutil.copytree(folder / "src", dest / "src")
        src = dest / "src" / file
        text = src.read_text()
        edited = text + after if before is None else text.replace(before, after, 1)
        raw.require(edited != text, case)
        src.write_text(edited)
        yield dest


def compile_negative(folder):
    for mode in flow.MODES:
        raw.launch(mode, folder, 3, output=strings.OUT, response=flow.SIZE)
    response = (folder / "parallel.bin").read_bytes()
    raw.require(response == (folder / "cpu-indexed.bin").read_bytes(), folder)
    product = graph.decode(raw, folder, "parallel")
    raw.write(folder / "product.json", product)
    row = dict(response=raw.sha(response), trap=graph.base.trap(folder, strings.OUT))
    if folder.name in raw.INVALID:
        raw.require(product["error"] and not (folder / "native.o").exists(), folder)
        return dict(row, error=product["error"])
    flow.check_object(folder, product)
    failed = {
        b["path"]: dict(status=b["status"], at=b["at"])
        for b in product["owners"]
        if b["reason"]
    }
    entry = strings.ENTRIES[1]
    raw.require(
        set(failed) == {entry, entry + strings.CLOSURE}
        and product["accepted"] == 72
        and all(not b["symbol"] for b in product["owners"] if b["reason"]),
        failed,
    )
    return dict(row, missing=failed)


def compile_source(folder, case):
    row = strings.compile_source(
        folder, case, extra_generated=len(TRAITS) if case == "edit" else 0
    )
    if case == "original":
        row["invalid"] = {p.name: compile_negative(p) for p in negatives(folder)}
    return row


def stock_library(folder, xid, *, fail=False):
    lib = folder / "librustc_lexer.rlib"
    result, _ = raw.stock(
        folder,
        "reference",
        [
            raw.control.RUSTC,
            "--edition=2018",
            "--crate-name=rustc_lexer",
            "--crate-type=rlib",
            "-O",
            "--cap-lints=allow",
            "--extern",
            f"unicode_xid={xid}",
            "--error-format=json",
            folder / "src/lib.rs",
            "-o",
            lib,
        ],
        fail=fail,
    )
    raw.require(lib.exists() != fail, folder)
    return result


def compare_negative(folder, row, xid):
    if "error" in row:
        row.update(raw.compare_stock(folder.name, folder, xid, row))
        return
    result = stock_library(folder, xid, fail=True)
    errors = [json.loads(line) for line in result.stderr.splitlines()]
    primary = [
        s["byte_start"]
        for d in errors
        if (d.get("code") or {}).get("code") == "E0308"
        for s in d["spans"]
        if s["is_primary"] and Path(s["file_name"]).name == "unescape.rs"
    ]
    raw.require(primary, errors)
    base = sum(len(file) for file in raw.inputs(folder / "src")[:2])
    for failure in row["missing"].values():
        failure["offset"] = failure["at"] - base
        failure["position_matches"] = failure["offset"] in primary
    row.update(code="E0308", stock_primary=primary)


def compare(folder, row, xid):
    extra = len(TRAITS) if folder.name == "edit" else 0
    fixtures = strings.compare(folder, row, xid, extra_generated=extra)
    if folder.name == "broken":
        return fixtures
    for case, negative in row.get("invalid", {}).items():
        compare_negative(folder.parent / case, negative, xid)
    product = json.loads((folder / "product.json").read_text())
    hir = (folder / "oracle-hir.out").read_text()
    stock = raw.oracle.parse(hir, folder / "src/lib.rs")
    thir = graph.base.parse_thir((folder / "thir.out").read_text())
    row["captures"] = captures.compare(raw, folder, product, stock, hir, thir)
    verified = graph.compare_nonflow(raw, folder, product, stock, thir)
    symbols = {f"raw_{i:03}": b["path"] for i, b in enumerate(product["owners"], 1)}
    flow_paths = {symbols[s] for s in row["bindings"].values()}
    raw.require(
        len(flow_paths) == 35
        and len(verified) == 39 + extra
        and not flow_paths.intersection(verified)
        and flow_paths.union(verified) == {s["path"] for s in stock},
        folder,
    )
    # The scanner probe has its own files. Reuse its exact native object.
    dest = folder / "other-owners"
    shutil.copytree(folder / "src", dest / "src")
    obj = dest / "native.o"
    shutil.copyfile(folder / "native.o", obj)
    raw.require(raw.sha(obj.read_bytes()) == row["object"], folder)
    stock_library(dest, xid)
    calls = graph.stock_client.test(raw, folder.name, dest, product, xid, stock)
    raw.require(
        len(calls["called"]) == len(set(calls["called"])) == len(verified), calls
    )
    if extra:
        (fresh,) = [
            name
            for name in calls["enum_symbols"]
            if re.fullmatch(r"Fresh[0-9a-f]{8}", name)
        ]
        raw.require(
            set(calls["enum_symbols"][fresh]) == set(TRAITS)
            and calls["enum_cases"][fresh] > 4,
            fresh,
        )
    row.update(nonflow=verified, probes=calls)
    print(folder.name, len(flow_paths), len(verified), calls["enum_cases"])
    return fixtures


if __name__ == "__main__":
    flow.main(
        experiment=HERE.name,
        output=strings.OUT,
        prepare=source,
        compile_source=compile_source,
        oracle=compare,
        changes=strings.literals.escapes.iterator.streams.fixture_changes,
        trace_extra=13,
        check_trace=strings.warp.check_trace,
        expected_changes=("punctuation", "numbers"),
    )
