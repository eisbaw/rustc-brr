"""Measure multi-block source indexing without changing translation-unit boundaries."""

from contextlib import ExitStack
from pathlib import Path
import random
import runpy
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "executable-cargo"))
from workload import prepare, ex, programs, require
from build import build

direct = runpy.run_path(str(HERE.parent / "source-executable/run.py"))["build"]
MODES = ("cpu", "gpu", "scan")


def service(folder, mode, slots, trace=False):
    srv = ex.service(folder, mode, slots, trace)
    if mode == "scan":
        srv.settings["GPU_SOURCE_SCAN"] = "1"
    return srv


def edges(root, services):
    # The comment crosses many lexing blocks. Move a real declaration
    # across a power-of-two boundary with a single whitespace edit.
    header = programs.main("total") + "const B: u64 = A + 5;\n"
    body = """pub fn total(n: u64) -> u64 { lower(n) * B }
fn lower(n: u64) -> u64 { n + A }
const A: u64 = 7;
"""
    before = (
        header
        + "// fn ghost pub const"
        + "." * (4094 - len(header) - len("// fn ghost pub const"))
        + "\n"
    )
    require(len(before) == 4095, len(before))
    valid = before + body
    cases = {
        "left": valid,
        "right": before + "\n" + body,
        "changed": valid.replace("= 7;", "= 9;"),
    }
    result = {}
    code = {}
    for name, text in cases.items():
        src = root / (name + ".rs")
        src.write_text(text)
        rows = [
            direct(root / (name + "-" + mode), src, mode, srv)
            for mode, srv in [("stock", None), *services.items()]
        ]
        require(
            len({r["digest"] for r in rows[1:]}) == 1
            and all(r["outputs"] == rows[0]["outputs"] for r in rows),
            name,
        )
        file = root / (name + "-scan") / name
        symbols = [
            line.split()
            for line in ex.control.output("readelf", "-Ws", file).splitlines()
            if " FUNC " in line
        ]
        require(
            [(f[-1].split("_")[-1], f[5]) for f in symbols]
            == [("total", "DEFAULT"), ("lower", "HIDDEN")],
            symbols,
        )
        elf = rows[-1]["elf"]
        start = elf["entry_call"] - 4
        code[name] = file.read_bytes()[start : start + elf["text"]]
        result[name] = rows[0]["outputs"]
    require(
        code["left"] == code["right"] != code["changed"],
        "text changed with whitespace or edit was lost",
    )
    require(result["left"] == result["right"] != result["changed"], result)
    errors = {
        "duplicate": valid + "fn lower(n: u64) -> u64 { n }\n",
        "cycle": valid.replace("= 7;", "= B;"),
        "unknown": valid.replace("lower(n)", "other(n)"),
        "items": programs.main("f0")
        + "".join(f"fn f{i}(n: u64) -> u64 {{ n }}\n" for i in range(2049)),
        "marks": programs.main("f0")
        + "".join(f"pub fn f{i}(n: u64) -> u64 {{ n }}\n" for i in range(2049)),
        "nodes": programs.main("f0")
        + "".join(
            f"fn f{i}(n: u64) -> u64 {{ n" + " + 1" * 20 + " }\n" for i in range(1850)
        ),
    }
    for name, text in errors.items():
        src = root / (name + ".rs")
        src.write_text(text)
        diagnostics = []
        for mode, srv in services.items():
            dest = root / (name + "-" + mode)
            direct(dest, src, mode, srv, bad=True)
            diagnostics.append((dest / "stderr").read_text())
        require(len(set(diagnostics)) == 1, (name, diagnostics))
        reason = {"duplicate": 11, "cycle": 13, "unknown": 10}.get(name, 7)
        require(diagnostics[0].startswith(f"SRC6 diagnostic={reason} "), diagnostics)
        result[name] = diagnostics[0]
    return result


def trial(root, kind, phase, mode, srv):
    if kind == "cargo":
        return build(root, mode, phase, srv, cold=phase == "cold")
    row = direct(root / (phase + "-" + mode), root / "models.rs", mode, srv)
    return dict(
        products={"models": row},
        wall_ns=row["wall_ns"],
        total_ns=row["wall_ns"] + (srv.stats["startup_ns"] if phase == "cold" else 0),
    )


def result(root, kind):
    root.mkdir(exist_ok=True)
    is_direct = kind == "direct"
    slots = 1 if is_direct else 8
    if is_direct:
        (root / "models.rs").write_text(programs.models())
    rng = random.Random(programs.SEED)
    groups = {"cold": {}}
    for mode in rng.sample(MODES, len(MODES)):
        with service(root / ("cold-service-" + mode), mode, slots) as srv:
            groups["cold"][mode] = trial(root, kind, "cold", mode, srv)

    def digests(row):
        return {k: p["digest"] for k, p in row["products"].items()}

    reference = digests(groups["cold"]["cpu"])
    require(len(reference) == slots, reference)
    with ExitStack() as stack:
        services = {m: stack.enter_context(service(root / m, m, slots)) for m in MODES}
        order = ["warmup", *map(str, range(9 if is_direct else 3))]
        for phase in order:
            groups[phase] = {
                m: trial(root, kind, phase, m, services[m])
                for m in rng.sample(MODES, len(MODES))
            }
        if is_direct:
            ex.write(root / "controls.json", edges(root, services))
    for phase, batch in groups.items():
        require(all(digests(r) == reference for r in batch.values()), phase)
    traces = {}
    for mode in ("gpu", "scan"):
        with service(root / ("traced-" + mode), mode, slots, True) as srv:
            row = trial(root, kind, "trace", mode, srv)
            require(digests(row) == reference, mode)
        data = ex.trace(srv, row["wall_ns"])
        ex.write(root / ("trace-" + mode + ".json"), data)
        stages = data.pop("totals_ns")
        traces[mode] = dict(
            times_ns=stages,
            union_ns=data["kernel_union_ns"],
            overlap_us=data["overlap_us"],
        )
    ns = {
        phase: {m: r["total_ns"] for m, r in batch.items()}
        for phase, batch in groups.items()
    }
    paired = {m: [ns[p][m] / ns[p]["scan"] for p in order[1:]] for m in MODES[:-1]}
    summary = dict(
        times_ns=ns,
        paired=paired,
        speed={m: median(ratios) for m, ratios in paired.items()},
        warm_ms={m: median(ns[p][m] for p in order[1:]) / 1e6 for m in MODES},
        traces=traces,
    )
    for m, stages in traces.items():
        t = stages["times_ns"]
        stages["index_and_seal_ns"] = (
            t["catalog"] + t["seal"]
            if m == "gpu"
            else t["mark_tiles"] + t["catalog_tiles"] + t["seal_offsets"]
        )
    summary["index_and_seal_speed"] = (
        traces["gpu"]["index_and_seal_ns"] / traces["scan"]["index_and_seal_ns"]
    )
    print(kind, summary["warm_ms"], summary["speed"], flush=True)
    ex.write(root / "schedule.json", summary)
    return summary


def main():
    root = prepare("source-scan", modes=MODES, edit=None)
    require(
        ex.control.output(ex.DRIVER, "--version") == ex.control.worker_sources(),
        ex.DRIVER,
    )
    direct_result = result(root / "direct", "direct")
    cargo_result = result(root, "cargo")
    ex.write(root / "comparison.json", dict(direct=direct_result, cargo=cargo_result))


if __name__ == "__main__":
    main()
