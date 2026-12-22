"""Measure and challenge native inference of the iterator and its token graph."""
from functools import partial
import importlib.util
import os
from pathlib import Path
import re
import struct
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-infer"))
import run as infer
from projection import CANONICAL, FORK, Image, control, invoke, projection, require, sha, write

spec = importlib.util.spec_from_file_location("iterator", HERE.parent / "lexer-iterator/run.py")
itr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(itr)
worker = partial(infer.worker, bodies=itr.BODIES)

# Reviewed empty-crate signatures, impls, where clauses and associated types.
SCHEMA = "1ff7bc0cb7353e01aa3f5622dc89549d9954236da8dfa8d73a4418e96a5d2c74"


def declarations(raw):
    def item(expr):
        number, = re.findall("^" + expr, raw, re.MULTILINE)
        return int(number)
    words = [0x31444349, item(r"fn (\d+) 2 std::iter::from_fn "), item(r"FnMut (\d+) "),
             item(r"impl std::iter::Iterator (\d+) <std::iter::FromFn"),
             item(r"impl std::ops::Index (\d+) <str as "),
             item(r"impl std::slice::SliceIndex (\d+) <std::ops::RangeFrom<usize> as "),
             item(r"impl std::iter::Iterator (\d+) <std::str::Chars"),
             item(r"impl std::clone::Clone (\d+) <std::str::Chars")]
    for idx in words[1], words[3]:
        bounds, = re.findall(f"^bounds {idx} (.*)", raw, re.MULTILINE)
        require("FnMut<()>" in bounds and "FnOnce::Output" in bounds and
                "Term::Ty(std::option::Option<T/#0>)" in bounds, bounds)
    for expected in [f"assoc {words[3]} Item T/#0", f"assoc {words[5]} Output str",
                     f"assoc {words[6]} Item char", "SliceIndex::Output"]:
        require(expected in raw, expected)
    return struct.pack("<8I", *words)


def submit(d, args, case, trailer):
    row = projection.project(d, FORK, args, "QIN4", "QIN4", extra=CANONICAL)
    path = d / "QIN4.qin"
    q = Image(path)
    require(q.magic == b"QIN4" and len(q.bodies) == 74 and not q.typed, path)
    packet = path.read_bytes() + trailer
    (d / "packet.qin").write_bytes(packet)
    row.update(input=sha(packet), bytes=len(packet), candidates=len(q.candidates))
    error = {"loan": 499, "bound": 95, "borrowed": 95}.get(case, 0)
    # No stock build, typed export, or --facts replay exists for this input yet.
    for mode in infer.MODES:
        row[mode] = worker(d, mode, "packet", mode, error=error)
    for k in ("error", "at", "owner") if error else ("sha",):
        require(row["cpu"][k] == row["gpu"][k], (case, k))
    return row


def verify_calls(d):
    q = Image(d / "QIN5.qin")
    stock = itr.lowering.stock.thir(d, q)
    selected = direct = 0
    for owner in itr.BODIES:
        for i, call in stock[owner]["calls"].items():
            sig = call["signature"]
            if q.typed[i][5]:
                require(call["target"] == q.typed[i][4:6], (i, call))
                args = q.text(q.typed[i][7]) or "[]"
                require("Binder { value: " + args + ", bound_vars:" in sig, (i, sig, args))
                selected += 1
            else:
                require(q.text(q.typed[q.children(i)[0]][0]) == sig, (i, call))
                direct += 1
    raw = (d / "stock-thir.out").read_text()
    upvars, = re.findall(r"closure_id: DefId\(0:65 .*?\n +args: .*?\n +upvars: (.*?)\n +movability:", raw, re.S)
    local, = re.findall(r"id: LocalVarId\(HirId\(DefId\(0:(\d+) ~ .*?\)\.(\d+)\)\)", upvars)
    capture, = [c for c in q.captures if c[0] == 65]
    require(tuple(map(int, local)) == q.nodes[capture[2]][:2] and
            "borrow_kind:" not in upvars and "ty: &'{erased} str" in upvars, capture)
    require(selected and direct, "missing calls")
    return dict(selected=selected, direct=direct, moved=local)


def verify(d, row, case, args, dep):
    if case == "borrowed":
        _, msg = invoke(d, "stock", [itr.STOCK, *args, "--emit=metadata",
                                      "-o", d / "unexpected.rmeta"], code=1)
        require("E0373" in msg and not (d / "unexpected.rmeta").exists(), msg)
        return
    row["control"] = itr.prepare(d, case, dep, args=args)
    if case == "bound":
        require(row["gpu"]["owner"] == 63, row["gpu"])
        return
    if case == "loan":
        q = Image(d / "QIN4.qin")
        start, = [a for a, _, f, _ in q.files if q.text(f).endswith("/lib.rs")]
        span = [v - start for v in q.nodes[row["gpu"]["at"]][3:5]]
        require(span == row["control"]["E0499"], span)
        return
    row["calls"] = verify_calls(d)
    invoke(d, "mir", [d.parents[1] / "mir", d / "QIN5.qin", d / "typed.lir"])
    for mode in infer.MODES:
        facts = worker(d, "facts-" + mode, "packet", mode, option="--facts")
        row["compare-" + mode] = infer.infer_check.compare(d, facts, [9, *itr.BODIES])
        typed = row["typed-" + mode] = worker(d, "typed-" + mode, "QIN5", mode, policy="typed")
        require(typed["sha"] == facts["sha"] == row[mode]["sha"], mode)
        row[mode]["client"] = itr.execute(d, mode, dep)
    print(case, row["compare-gpu"], [row[k]["warm_us"] for k in ("cpu", "gpu", "typed-cpu", "typed-gpu")])


def challenges(d, row, args):
    row["providers"] = infer.providers(d, args)
    packet = bytearray((d / "packet.qin").read_bytes())
    # Remove only the impl of SliceIndex<str> for RangeFrom<usize>.
    packet[-12:-8] = bytes(4)
    (d / "missing-impl.qin").write_bytes(packet)
    for mode in infer.MODES:
        refused = d / ("prefilled-" + mode + ".o")
        _, log = invoke(d, "prefilled-" + mode, [d.parents[1] / "resolved" / mode,
                         d / "QIN5.qin", refused], code=2)
        require(not refused.exists() and "expected untyped QIN4" in log, log)
        row["impl-" + mode] = worker(d, "impl-" + mode, "missing-impl", mode, error=95)
        row["all-" + mode] = worker(d, "all-" + mode, "packet", mode, option="--all", error=95)
        row["missing-" + mode] = worker(d, "missing-" + mode, "packet", mode, option="--missing", error=404)
    require(row["all-cpu"]["owner"] == row["all-gpu"]["owner"], "first rejection")


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="iterator-infer-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    info["schema"] = infer.infer_check.external(root, source=HERE / "core.rs", schema=SCHEMA)
    trailer = declarations((root / "core.out").read_text())
    info["compilers"] = infer.compile_workers(root, typed="lexer-iterator", resolved="iterator-infer")
    os.sched_setaffinity(0, {6})
    info["cpu"] = sorted(os.sched_getaffinity(0))
    dep = root / "libunicode_xid.rlib"
    info["dep_us"], _ = invoke(root, "dep", [itr.STOCK, "--edition=2015", "--crate-name=unicode_xid",
        "--crate-type=lib", "-O", "-Cpanic=abort", "-Cembed-bitcode=no", "--cfg",
        'feature="default"', itr.unicode_source("unicode-xid", "0.2.6"), "-o", dep])
    info["dep"] = sha(dep.read_bytes())
    write(root / "identity.json", info)
    report = {}
    for case in ("original", "edited", "loan", "bound", "borrowed"):
        d = root / case / "lexer"
        args = itr.source(d, case, dep)
        row = report[case] = submit(d, args, case, trailer)
        verify(d, row, case, args, dep)
        if case == "original":
            challenges(d, row, args)
            report["device"] = infer.profile(root, d, row["gpu"], image="packet.qin")
        if case in ("original", "edited"):
            row["latency"] = infer.latency(d, args, row["gpu"]["sha"], declarations=trailer)
        write(root / "progress.json", report)
    a, b = [report[c]["gpu"] for c in ("original", "edited")]
    require(a["sha"] != b["sha"] and a["client"]["tokens"] > b["client"]["tokens"], "stale code")
    write(root / "results.json", report)
    print("verified", a["client"]["tokens"], b["client"]["tokens"], report["device"]["kernel_us"])


if __name__ == "__main__":
    main()
