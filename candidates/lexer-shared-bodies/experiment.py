"""Compare whole CUDA compilations and inspect the slowest parser and lowering jobs."""

import json
from pathlib import Path
import runpy
from statistics import median
import subprocess
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
parity = SimpleNamespace(
    **runpy.run_path(str(HERE.parent / "lexer-owner-parity/experiment.py"))
)
previous = SimpleNamespace(
    **runpy.run_path(str(HERE.parent / "lexer-warp-delimiters/experiment.py"))
)
raw, strings, flow = parity.raw, parity.strings, parity.flow
OUT = raw.ROOT / "runs" / HERE.name


def diagnose(folder, worker, row, *, observe=None):
    """Device cycle intervals are local to a block and are never added across SMs."""
    owners = json.loads((folder / "product.json").read_text())["owners"]
    samples = []
    for i in range(3):
        target = folder / f"diagnostic-{i}.bin"
        result = subprocess.run(
            [worker / "gpu", folder / "src", target, "1"],
            cwd=folder,
            timeout=90,
            check=True,
            capture_output=True,
            env=dict(raw.ENV, LEXER_PARALLEL="1", LEXER_FRAGMENT_AUDIT="1"),
        )
        raw.require(raw.sha(target.read_bytes()) == row["response"], target)
        (folder / f"diagnostic-{i}.log").write_bytes(result.stdout)
        lines = result.stdout.decode().splitlines()
        head, count = lines[0].split()
        raw.require(head == "reserved" and 0 < int(count) <= 384, head)
        parse, parts, phases = {}, {}, {}
        for line in lines[1:-1]:
            tag, *fields = line.split()
            k, *values = map(int, fields)
            if tag == "part":
                (parts[k],) = values
            elif tag == "parse":
                (parse[k],) = values
            elif tag == "cycles":
                phases[k] = dict(
                    zip(("load", "walk", "publish", "layout"), values, strict=True)
                )
            elif observe is not None and tag in ("arms", "worker"):
                observe(i, owners[k - 1], tag, values)
            else:
                raw.require(tag in ("parent", "fragment"), tag)
        raw.require(
            set(parse) == set(phases) == set(range(1, len(owners) + 1))
            and set(parts) == set(range(1, int(count) + 1)),
            target,
        )
        # Fragment IDs depend on atomic allocation order. Use only the maximum.
        samples.append(
            dict(parse=parse, phases=phases, longest_fragment=max(parts.values()))
        )
    stages = {}
    for k, body in enumerate(owners, 1):
        stats = {
            phase: median(s["phases"][k][phase] for s in samples)
            for phase in samples[0]["phases"][k]
        }
        if body["ir"][0][0] == 80:
            raw.require(min(stats.values()) > 0, (body["path"], stats))
        stages[body["path"]] = dict(
            parse=median(s["parse"][k] for s in samples), **stats
        )
    longest = median(s["longest_fragment"] for s in samples)
    print(
        "cycles",
        {
            p: max(stages, key=lambda k: stages[k][p])
            for p in ("walk", "parse", "layout")
        },
        "fragment",
        longest,
    )
    return dict(owners=stages, longest_fragment=longest)


def check_trace(trace):
    strings.warp.index.check_trace(trace)
    names = [s["name"].split("(")[0] for s in trace]
    raw.require(
        "syntax::pairWarps" in names
        and names[-3:] == ["flow::sharedBodies", "graph::offsets", "flow::artifact"],
        names,
    )


def compiler(folder, case, *, output):
    return strings.compile_source(
        folder,
        case,
        output=output,
        extra_generated=len(parity.TRAITS) if case == "edit" else 0,
    )


def compile_source(folder, case):
    row = strings.warp.index.compile_source(
        folder,
        case,
        baseline=previous.OUT,
        output=OUT,
        labels=("global", "shared"),
        baseline_extra=13,
        check_baseline=previous.check_trace,
        compiler=compiler,
        original=previous.ORIGINAL,
    )
    if case == "original":
        row["cycles"] = diagnose(folder, OUT, row)
    return row


if __name__ == "__main__":
    flow.main(
        output=OUT,
        prepare=parity.source,
        compile_source=compile_source,
        oracle=parity.compare,
        changes=strings.literals.escapes.iterator.streams.fixture_changes,
        trace_extra=13,
        check_trace=check_trace,
        expected_changes=("punctuation", "numbers"),
    )
