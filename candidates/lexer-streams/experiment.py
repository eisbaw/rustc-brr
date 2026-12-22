"""Check actual AArch64 token streams after CPU/CUDA source compilation."""

from pathlib import Path
import runpy
import secrets
import sys
import profile_hot
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
flow = SimpleNamespace(**runpy.run_path(str(HERE.parent / "lexer-flow/experiment.py")))
raw = flow.raw
OUT = (
    raw.ROOT
    / "runs"
    / ("lexer-streams-parallel" if sys.argv[1:] == ["--parallel"] else "lexer-streams")
)
DEPENDENTS = ("number", "advance_token", "first_token")
METHODS = (
    set(flow.METHODS)
    | set(DEPENDENTS)
    | {"raw_double_quoted_string", "lifetime_or_char"}
)


def source(root, case):
    folder = flow.source(root, case)
    if case == "edit":
        file = folder / "src/lib.rs"
        text = file.read_text()
        branch = "';' => Semi,"
        raw.require(text.count(branch) == 1, case)
        tag = secrets.choice(["Plus", "Percent", "Unknown"])
        file.write_text(text.replace(branch, f"';' => {tag},"))
    return folder


def compile_source(folder, case):
    return flow.compile_case(
        folder, case, output=OUT, methods=METHODS, dependents=DEPENDENTS
    )


def compare(folder, row, xid):
    if folder.name == "broken":
        return flow.compare(folder, row, xid)
    raw.require(
        [raw.sha(f) for f in raw.inputs(folder / "src")] == row["sources"], folder
    )
    code = (
        (HERE / "probe.rs")
        .read_text()
        .replace("// BRIDGE", flow.graph.base.client.BRIDGE)
    )
    for name in ("advance_token", "first_token"):
        code = code.replace("SYMBOL_" + name, row["bindings"][name])
    (folder / "probe.rs").write_text(code)
    raw.require(raw.sha((folder / "native.o").read_bytes()) == row["object"], folder)
    raw.stock(
        folder,
        "link",
        [
            raw.control.RUSTC,
            "--edition=2018",
            "-O",
            "-Cdebug-assertions=no",
            "--cap-lints=allow",
            "--extern",
            f"unicode_xid={xid}",
            "probe.rs",
            "-Clink-arg=native.o",
            "-o",
            "probe",
        ],
    )
    observed, _ = raw.stock(folder, "calls", [folder / "probe"])
    lines = observed.stdout.decode().splitlines()
    raw.require(
        len(lines) == 5 and all(int(line.split()[1]) > 0 for line in lines), lines
    )
    row["counts"] = {line.split()[0]: int(line.split()[1]) for line in lines}
    if folder.name == "original":
        row["stock"] = profile_hot.profile(raw, folder, row, xid)
    else:
        row["linked"] = profile_hot.linked(raw, folder, row)
    return lines[:2]


if __name__ == "__main__":
    flow.main(
        output=OUT,
        prepare=source,
        compile_source=compile_source,
        oracle=compare,
        expected_changes=("punctuation", "numbers"),
    )
