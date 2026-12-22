"""Verify parallel match lowering against the same ordered device compiler."""

from pathlib import Path
import runpy
import shutil
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
shared = SimpleNamespace(
    **runpy.run_path(str(HERE.parent / "lexer-shared-bodies/experiment.py"))
)
flow, raw = shared.flow, shared.raw
OUT = raw.ROOT / "runs" / HERE.name


def check_trace(trace):
    shared.strings.warp.index.check_trace(trace)
    names = [s["name"].split("(")[0] for s in trace]
    raw.require(
        "syntax::pairWarps" in names
        and names[-3:] == ["flow::matchBodies", "graph::offsets", "flow::artifact"],
        names,
    )


def diagnose(folder, row):
    groups = [{} for _ in range(3)]

    def observe(sample, owner, tag, values):
        path = owner["path"]
        if tag == "arms":
            count, warps = values
            if count:
                children = [
                    [owner["graph"][k] for k in n["children"][1:]]
                    for n in owner["graph"][1:]
                    if n["kind"] == "Match"
                ]
                raw.require(
                    warps == 4
                    and count >= warps * 2
                    and any(
                        len(arms) == count and all(x["kind"] == "Arm" for x in arms)
                        for arms in children
                    ),
                    path,
                )
                groups[sample][path] = dict(count=count, warps=warps, intervals={})
        elif tag == "worker":
            warp, start, end = values
            spans = groups[sample][path]["intervals"]
            raw.require(warp not in spans and start < end, values)
            spans[warp] = (start, end)

    row["cycles"] = shared.diagnose(folder, OUT, row, observe=observe)
    for group in groups:
        raw.require(
            {"{impl#1}::advance_token", "unescape::scan_escape"} <= group.keys(), group
        )
        for item in group.values():
            spans = item["intervals"]
            raw.require(set(spans) == set(range(item["warps"])), spans)
            # All worker warps run within one block on the same SM.
            item["overlap_cycles"] = min(end for _, end in spans.values()) - max(
                start for start, _ in spans.values()
            )
            raw.require(item["overlap_cycles"] > 0, spans)
    row["arm_jobs"] = groups
    print(folder.name, groups[0])


def invalid_advance_token(folder, output, case, before, after):
    dest = folder.parent / case
    shutil.copytree(folder / "src", dest / "src")
    lib = dest / "src/lib.rs"
    text = lib.read_text()
    raw.require(text.count(before) == 1, lib)
    lib.write_text(text.replace(before, after))
    raw.launch("cpu-indexed", dest, 3, output=output, response=flow.SIZE)
    for worker in (shared.OUT, output):
        trial = dest / worker.name
        shutil.copytree(dest / "src", trial / "src")
        raw.launch("parallel", trial, 3, output=worker, response=flow.SIZE)
        raw.require(
            (trial / "parallel.bin").read_bytes()
            == (dest / "cpu-indexed.bin").read_bytes(),
            trial,
        )
    product = flow.graph.decode(raw, dest, "cpu-indexed")
    flow.check_object(dest, product)
    failed = {b["path"]: b["status"] for b in product["owners"] if b["reason"]}
    raw.require(
        set(failed)
        == {
            "{impl#1}::advance_token",
            "first_token",
            "tokenize",
            "tokenize::{closure#0}",
        }
        and all(not b["symbol"] for b in product["owners"] if b["reason"]),
        failed,
    )
    return failed


def compile_source(folder, case):
    row = shared.strings.warp.index.compile_source(
        folder,
        case,
        baseline=shared.OUT,
        output=OUT,
        labels=("ordered", "arms"),
        baseline_extra=13,
        check_baseline=shared.check_trace,
        compiler=shared.compiler,
        original=shared.previous.ORIGINAL,
    )
    if case != "broken":
        diagnose(folder, row)
    if case == "original":
        row["incompatible"] = invalid_advance_token(
            folder, OUT, "incompatible", "';' => Semi,", "';' => true,"
        )
    return row


if __name__ == "__main__":
    flow.main(
        output=OUT,
        prepare=shared.parity.source,
        compile_source=compile_source,
        oracle=shared.parity.compare,
        changes=shared.strings.literals.escapes.iterator.streams.fixture_changes,
        trace_extra=13,
        check_trace=check_trace,
        expected_changes=("punctuation", "numbers"),
    )
