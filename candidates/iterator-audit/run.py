"""Audit the fused iterator compiler and the independent batch schedule on GX10."""
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "iterator-driver"))
from service import build_tools, cargo, control, FORK, invoke, load, require, session, sha, write

fused = load("fused", "iterator-fused/run.py")
batch = load("batch", "iterator-batch/run.py")
itr = batch.itr
TOOLS = ("memcheck", "racecheck", "synccheck")


def sanitize(d, tool, cmd, extra=None):
    log = d / (tool + ".log")
    wall, _ = invoke(d, tool, ["compute-sanitizer", "--tool", tool, "--error-exitcode", "42",
                     "--log-file", log, *cmd], extra=extra)
    marker = "RACECHECK SUMMARY: 0 hazards" if tool == "racecheck" else "ERROR SUMMARY: 0 errors"
    require(marker in log.read_text(), (tool, log))
    print(d.name, marker, flush=True)
    return dict(us=wall, log=sha(log.read_bytes()))


def mixed(root, info):
    d = root / "batch"
    d.mkdir()
    (d / "single").mkdir()
    info["single_reference"] = itr.lowering.compile_workers(d / "single", batch.SINGLE / "worker.cu")
    info["batch"] = itr.lowering.compile_workers(d, batch.HERE / "worker.cu", threads=True)
    inputs = batch.prepare(d)
    report = dict(inputs=inputs)
    for tag, items in (("complete", inputs[:8]), ("mixed", inputs[:3] + [inputs[8]] + inputs[4:8])):
        case = report[tag] = {}
        for tool in TOOLS:
            out = d / tag / tool
            out.mkdir(parents=True)
            metrics = case[tool] = sanitize(out, tool, [d / "gpu", out, "1",
                                              *[item["file"] for item in items]],
                                          {"BATCH_ADMISSION_US": "0"})
            raw = json.loads((out / (tool + ".out")).read_text())
            metrics["verified"] = sorted(batch.analyze(out, raw, items, "gpu", 1)["policies"])
    return report


def replay(root, tag, sample):
    d = root / "attempts" / tag
    result = {}
    for tool in TOOLS:
        obj = d / (tool + ".o")
        result[tool] = sanitize(d, tool, [root / "single/gpu", d / "input.qin", obj, "2"],
                                sample["receipt"]["env"]["worker"])
        require(sha(obj.read_bytes()) == sample["receipt"]["native_sha256"], "replay differed")
    return result


def verify_service(root, drivers):
    tickets = set()
    for item in drivers["requests"]:
        d = root / "attempts" / item["tag"]
        rec = json.loads((d / "receipt.json").read_text())
        require(item["ticket"] == rec["ticket"] and rec["ticket"] not in tickets, "ticket")
        tickets.add(rec["ticket"])
        require(rec["generation"] == drivers["generation"] and rec["published"] == item["published"],
                "unexpected driver generation or publication")
        expected = drivers["processes"].copy()
        if not rec["published"]:
            del expected["encode"]
        require(rec["processes"] == expected, rec["processes"])
        identity = rec["generation"] + rec["ticket"] + rec["nonce"] + sha((d / "input.qin").read_bytes())
        require(sha(identity.encode()) == rec["request"], "wrong input or nonce")
    require(len(tickets) == 5, "incomplete driver sequence")


def live(root, cfg, driver, report):
    lib = Path(cfg["lib"])
    pristine = lib.read_bytes()
    base = report["base"] = cargo.build(root, cfg, "gpu", "base", probe=True)
    changed = {"bench_input", "unicode_xid"}
    try:
        # Keep the bad borrow in the selected graph. The QIN4 frontend must
        # hand it through so only the GPU rejects this request.
        itr.tokens.replace(lib, "Cursor::new(input).advance_token()",
            "let mut c = Cursor::new(input); let a = &mut c; let b = &mut c; a.bump(); b.advance_token()")
        report["stock"] = cargo.build(root, cfg, "stock", "stock", changed=changed, error="E0499")
        failed = report["loan"] = cargo.build(root, cfg, "gpu", "loan", changed=changed,
                                              fault="invalid-borrow", error="native compiler E0499")
        d = root / "attempts/loan"
        result = json.loads((d / "worker.out").read_text())
        require(result["error"] == 499 and result["owner"] == 62 and not result["output_bytes"]
                and not (d / "output.o").exists() and "encode" not in failed["failed"]["commands"], result)
        # Independently map the terminal site back to byte offsets only after rejection.
        raw = (d / "input.qin").read_bytes()
        require(raw[-32:].hex() == cfg["declarations"], "wrong schema")
        (d / "QIN4.qin").write_bytes(raw[:-32])
        q = itr.Image(d / "QIN4.qin")
        start, = [a for a, _, f, _ in q.files if q.text(f).endswith("/lib.rs")]
        span = [v - start for v in q.nodes[result["at"]][3:5]]
        report["span"] = span
        dep = Path(next(x.split("=", 1)[1] for x in failed["failed"]["commands"]["pack"]
                        if x.startswith("unicode_xid=")))
        _, log = invoke(d, "oracle", [itr.STOCK, lib, "--crate-name=rustc_lexer", "--edition=2018",
            "--extern", f"unicode_xid={dep}", "--crate-type=lib", "--emit=metadata",
            "--error-format=json", "-o", d / "unexpected.rmeta"], code=1)
        require(span == itr.tokens.native.guards.primary(log, "E0499", lib), span)
        lib.write_bytes(pristine)
        itr.tokens.replace(lib, *itr.EDIT)
        edit = report["edit"] = cargo.build(root, cfg, "gpu", "edit", edited=True, probe=True)
        require(edit["text"] != base["text"] and edit["output"] != base["output"], "stale edit")
        report["crossed"] = cargo.build(root, cfg, "gpu", "crossed", fault="crossed",
            stale=root / "attempts/base", changed=changed, error="wrong native response")
    finally:
        lib.write_bytes(pristine)
    retry = report["retry"] = cargo.build(root, cfg, "gpu", "retry", probe=True)
    for k in ("normalized", "text", "output", "image"):
        require(base[k] == retry[k], (k, "failed to restore"))
    verify_service(root, driver)
    report["sanitize"] = {tag: replay(root, tag, report[tag]) for tag in ("base", "edit")}


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="iterator-audit-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    invoke(root, "build-guards", ["g++", "-std=c++17", "-O3", "-fno-strict-aliasing",
                                   HERE / "guards.cpp", "-o", root / "guards"])
    invoke(root, "guards", [root / "guards"])
    report = dict(guards=json.loads((root / "guards.out").read_text()), driver={})
    cfg = cargo.setup(root)
    info["schema"] = fused.solver.infer.infer_check.external(root,
        source=fused.solver.HERE / "core.rs", schema=fused.solver.SCHEMA)
    lib, _ = cargo.stock_graph.journey.prepare(root / "path")
    cfg.update(lib=lib, project=root / "path/workspace", declarations=fused.read_schema(root, "inventory"))
    info.update(tools=build_tools(root), baseline=cfg, command=cargo.BUILD,
                workers=cargo.delivery.build_workers(root, fused.HERE / "worker.cu",
                                                     fused.HERE / "resident.cu"))
    write(root / "identity.json", info)
    with session(root, "gpu", cfg, info, report["driver"]) as driver:
        live(root, driver.config, report["driver"], report)
    write(root / "progress.json", report)
    report["batch"] = mixed(root, info)
    write(root / "identity.json", info)
    cargo.delivery.finish(root, report)


if __name__ == "__main__":
    main()
