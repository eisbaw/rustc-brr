"""One-upload inference through optimized native ELF during a frozen Cargo build."""
from contextlib import ExitStack
import json
from pathlib import Path
import random
from statistics import median
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "iterator-driver"))
from service import build_tools, cargo, clock, control, FORK, invoke, load, require, session, sha, write

solver = load("iterator_infer", "iterator-infer/run.py")
MODES = ("stock", "disabled", "cpu", "gpu")


def read_schema(root, tag):
    # Re-run the actual empty-crate reader during every process launch.
    record = json.loads((root / "core.json").read_text())
    invoke(root, tag, record["cmd"], extra=record["extra"])
    data = (root / (tag + ".out")).read_bytes()
    require(sha(data) == solver.SCHEMA, "external inventory changed")
    return solver.declarations(data.decode()).hex()


def launch(stack, root, mode, info, cfg, tag, record):
    start = clock()
    declarations = read_schema(root, tag + "-inventory")
    record["inventory_ns"] = clock() - start
    driver = stack.enter_context(session(root, mode, dict(cfg, declarations=declarations), info, record))
    record["begin_ns"] = start
    return driver.config


def validate(group):
    for k in ("normalized", "text", "image"):
        require(group["cpu"][k] == group["gpu"][k], k)
    require(all(g["output"] == group["stock"]["output"] for g in group.values()), "program")
    for mode in ("gpu", "cpu"):
        receipt = group[mode]["receipt"]
        require(receipt["env"]["pack"]["RUSTC_GPU_QUERY_DECLS"] == "1" and
                "RUSTC_GPU_QUERY_JOINT" not in receipt["env"]["pack"], "local type answers")
        require(receipt["published_ns"] > receipt["worker_end_ns"] and
                receipt["worker_begin_ns"] > receipt["begin_ns"], "publication order")


def screen(root, info, cfg, report, live=None):
    cold = live is None
    name = "cold" if cold else "steady"
    groups = report[name] = []
    rng = random.Random(107 + int(cold))
    for i in range(4):
        rows = {}
        for mode in rng.sample(MODES, len(MODES)):
            tag = f"{name}-{i}-{mode}"
            native = mode in ("cpu", "gpu")
            with ExitStack() as stack:
                settings = cfg
                if native and cold:
                    record = report["drivers"][tag] = {}
                    settings = launch(stack, root, mode, info, cfg, tag, record)
                elif native:
                    settings = live[mode]
                row = rows[mode] = cargo.build(root, settings, mode, tag, measure=i > 0,
                                               probe=i == 1 and mode in ("stock", "gpu"))
                row["elapsed_ns"] = (row["end_ns"] - record["begin_ns"]
                                     if native and cold else row["wall_ns"])
            if native and cold:
                for path in root.glob(mode + "-*.stderr"):
                    path.rename(root / "attempts" / tag / path.name)
        validate(rows)
        groups.append(rows)
        write(root / "progress.json", report)
    ratios = report["ratios"][name] = {
        "build": [r["stock"]["elapsed_ns"]/r["gpu"]["elapsed_ns"] for r in groups[1:]],
        "cpu_over_gpu": [r["cpu"]["elapsed_ns"]/r["gpu"]["elapsed_ns"] for r in groups[1:]],
        "program": [r["gpu"]["runtime_median_ns"]/r["stock"]["runtime_median_ns"] for r in groups[1:]]}
    print(name, "median ms", {k: median(r[k]["elapsed_ns"] for r in groups[1:])/1e6 for k in MODES})
    print(name, "ratios", ratios)


def readiness(root, cfg, report):
    # Cargo times are rounded to centiseconds. Use monotonic dispatch and
    # publication times for precise ordering of selected and downstream work.
    result = report["timelines"] = {}
    for mode in ("stock", "gpu"):
        tag = "schedule-" + mode
        sample = cargo.build(root, cfg, mode, tag, timings=True)
        page = root / "targets" / tag / "cargo-timings/cargo-timing.html"
        html = page.read_text()
        units, _ = json.JSONDecoder().raw_decode(html.split("const UNIT_DATA = ", 1)[1])
        by_name = {u["name"].replace("-", "_"): u for u in units}
        require(len(units) == 4 and by_name.keys() == cargo.UNITS, by_name.keys())
        lexer = by_name["rustc_lexer"]
        detail = result[mode] = dict(sample=sample, units=units)
        for parent, child in (("unicode_xid", "rustc_lexer"), ("rustc_lexer", "compiler")):
            a, b = by_name[parent], by_name[child]
            require(b["i"] in a["unblocked_units"] + a["unblocked_rmeta_units"], (a, b))
        detail["overlap_s"] = {}
        for name, a in by_name.items():
            if a is lexer:
                continue
            end = min(a["start"]+a["duration"], lexer["start"]+lexer["duration"])
            detail["overlap_s"][name] = max(0, end-max(a["start"], lexer["start"]))
        if mode == "stock":
            continue
        d = root / "attempts" / tag
        dispatch = {p.stem: json.loads(p.read_text())["begin_ns"] for p in d.glob("*.dispatch")}
        receipt = sample["receipt"]
        require(dispatch["unicode_xid"] < dispatch["rustc_lexer"] <= receipt["worker_begin_ns"] <
                receipt["worker_end_ns"] < receipt["published_ns"] <= dispatch["compiler"], dispatch)
        require(sample["requests"] == 1 and sample["image"] == report["steady"][1]["gpu"]["image"],
                "unexpected parallel request")
        detail.update(dispatch_ns=dispatch, consumer_delay_ns=dispatch["compiler"]-receipt["published_ns"])


def diagnostics(root, cfg, live, report):
    # Separate diagnostic replay. Require exact typed-independent input and
    # normalized native output before reading the provider and device profiles.
    single = dict(cfg, declarations=live["gpu"]["declarations"])
    direct = report["direct"] = cargo.build(root, single, "gpu", "direct")
    for k in ("image", "normalized", "text"):
        require(direct[k] == report["steady"][1]["gpu"][k] == report["cold"][1]["gpu"][k], k)
    report["trace"] = cargo.delivery.trace(root, direct)
    changed = {"bench_input", "unicode_xid"}
    report["forbidden"] = cargo.build(root, single, "gpu", "forbidden", fault="host",
                                      changed=changed, error="forbidden host query typeck_root")
    wrong = dict(live["gpu"], declarations="00"*32)
    report["wrong"] = cargo.build(root, wrong, "gpu", "wrong", fault="stale-schema",
                                  changed=changed, error="unexpected compiler binding")
    require(not report["wrong"]["failed"]["commands"], "stale service performed work")
    restored = report["restored"] = cargo.build(root, live["gpu"], "gpu", "restored")
    require(restored["normalized"] == direct["normalized"], "repair")


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="iterator-fused-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    start = clock()
    cfg = cargo.setup(root)
    info["pin_ns"] = clock() - start
    info["schema"] = solver.infer.infer_check.external(root, source=solver.HERE / "core.rs",
                                                       schema=solver.SCHEMA)
    info.update(tools=build_tools(root), baseline=cfg, command=cargo.BUILD,
                workers=cargo.delivery.build_workers(root, HERE / "worker.cu", HERE / "resident.cu"))
    write(root / "identity.json", info)
    report = dict(drivers={}, ratios={})
    screen(root, info, cfg, report)
    with ExitStack() as stack:
        live = {}
        for mode in ("cpu", "gpu"):
            record = report["drivers"][mode] = {}
            live[mode] = launch(stack, root, mode, info, cfg, mode, record)
        screen(root, info, cfg, report, live)
        readiness(root, live["gpu"], report)
        diagnostics(root, cfg, live, report)
        path = cargo.edit_path(root, live["gpu"], report, report["steady"][1]["gpu"]["text"])
        src = Path(path["lib"])
        original = src.read_bytes()
        try:
            src.write_bytes(original + b"\nfn broken(\n")
            report["syntax"] = cargo.build(root, path, "gpu", "syntax", fault="syntax",
                changed={"bench_input", "unicode_xid"}, error="unclosed delimiter")
        finally:
            src.write_bytes(original)
        retry = report["retry"] = cargo.build(root, path, "gpu", "retry")
        require(retry["normalized"] == report["direct"]["normalized"], "syntax recovery")
        cargo.freshness(root, live["gpu"], report)
    cargo.delivery.finish(root, report)


if __name__ == "__main__":
    main()
