"""Generate native library loans independently of stock borrowck and its facts."""
import json
from pathlib import Path
import runpy
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-library"))
lib = runpy.run_path(str(HERE.parent / "lexer-library/run.py"))
from inputs import STOCK, invoke, require, write
from image import Image

itr = lib["itr"]
BOUND = "lifetime may not live long enough"
ROOT = "let held = &mut chars; "
CHILD = ROOT + "let child = &mut *held; "
OTHER = "let other = &mut chars; other.next();"
CASES = {
    "original": ("", 0),
    "bound": ("", 10001),  # Private diagnostic, rustc has no E-number here.
    "mutable": (ROOT + "let second = &mut chars; held.next(); second.next();", 499),
    "permission": ("let held = &chars; let child = &mut *held; child.next();", 596),
    "shared": ("let held = &chars; let other = &mut chars; held.as_str(); other.next();", 502),
    "last": (ROOT + "held.next(); " + OTHER, 0),
    "reborrow": (CHILD + "child.next(); held.next();", 0),
    "sibling": (CHILD + "let second = &mut *held; child.next(); second.next();", 499),
    "parent": (CHILD + "held.next(); child.next();", 499),
    "branch": (ROOT + "if literal_text.is_empty() { " + OTHER + " } else { held.next(); }", 0),
    "join": (ROOT + "if literal_text.is_empty() { " + OTHER + " } held.next();", 499),
    "backedge": (ROOT + "loop { held.next(); if held.as_str().is_empty() { break; } " + OTHER + " }", 499),
    "loop": ("loop { " + ROOT + "held.next(); if held.as_str().is_empty() { break; } " + OTHER + " }", 0),
}


def fixture(root, dep, trailer, case, *, source_edit=None):
    folder = root / case
    args = itr.source(folder/"original", "original", dep)
    args[args.index("-Cpanic=abort")] = "-Cpanic=unwind"
    args[-1] = "--crate-type=rlib"
    args[0] = shutil.copytree(args[0].parent, folder/"src") / "lib.rs"
    src = args[0].with_name("unescape.rs")
    edit, code = CASES[case] if source_edit is None else ("", 0)
    if source_edit is not None:
        src = args[0]
        itr.tokens.replace(src, *source_edit)
    elif case == "bound":
        src = args[0]
        itr.tokens.replace(src, *itr.BOUND)
    elif edit:
        old = lib["resolved"]["OLD"]
        itr.tokens.replace(src, old, old + " " + edit)
    row = dict(code=code, file=src.name)
    stock = folder/"librustc_lexer.rlib"
    _, log = invoke(folder, "stock", [STOCK, *args, "--error-format=json", "--emit=link",
                    "-o", stock], code=int(bool(code)))
    require(stock.exists() == (not code), case)
    if code:
        rows = [json.loads(line) for line in log.splitlines() if line.startswith("{")]
        error, = [r for r in rows if r["message"] == BOUND and not r["code"]] if code == 10001 else [
            r for r in rows if r.get("code") and r["code"]["code"] == f"E{code:04}"]
        span, = [s for s in error["spans"] if s["is_primary"]]
        require(span["file_name"] == str(src), span)
        row["span"] = [span["byte_start"], span["byte_end"]]
    for policy in lib["POLICIES"]:
        d = folder / policy
        row[policy] = {"projection": lib["project"](d, args, policy, trailer)}
    return row, args, src


def client(d, dep, reference=None):
    exe = d / "exe-client"
    libpath = d / "librustc_lexer.rlib"
    invoke(d, "build", [STOCK, *lib["module"]["PROFILE"], HERE/"client.rs",
                        "--extern", f"rustc_lexer={libpath}", "-L", f"dependency={dep.parent}", "-o", exe])
    invoke(d, "client", ["timeout", "8", exe])
    stream = (d/"client.out").read_text()
    require(len(stream.splitlines()) == 10, stream)
    if reference is not None:
        require(stream == reference, (d, stream, reference))
        return itr.require_trap(exe, d/"trap-client", "gpu_rust_22")
    return stream


def main():
    kernels = lib["module"]["KERNELS"]
    kernels.insert(kernels.index("sizeBodies"), "optimizeIterator")
    root, dep = lib["resolved"]["derive"]["setup"](HERE, panic="unwind", worker_subdir="shared",
                                                worker_source=HERE.parent/"lexer-quality/worker.cu")
    trailer, report = lib["resolved"]["declarations"](root)
    for case, (_, code) in CASES.items():
        folder = root / case
        row, args, src = fixture(root, dep, trailer, case)
        report[case] = row
        if not code:
            row["reference"] = client(folder, dep)
        for policy in lib["POLICIES"]:
            d = folder / policy
            run = row[policy]
            q = Image(d/("QIN5.qin" if policy == "typed" else "QIN4.qin"))
            for mode in ("cpu", "gpu"):
                obj = run[mode] = lib["compile_one"](root, d, policy, mode, bool(code))
                require(obj["error"] == code, (case, policy, mode, obj))
                if code:
                    start, = [a for a, _, f, _ in q.files if q.text(f) == str(src)]
                    require([v-start for v in q.nodes[obj["at"]][3:5]] == row["span"], (case, obj))
            if not code:
                require(run["cpu"]["sha"] == run["gpu"]["sha"], d)
                run["rlib"] = lib["publish"](d, args, policy, "link")
                run["trap"] = client(d/"link", dep, row["reference"])
            print(case, policy, row.get("span", [run[m].get("warm_us") for m in ("cpu", "gpu")]), flush=True)
        if not code:
            require(row["typed"]["gpu"]["text"] == row["resolved"]["gpu"]["text"], case)
        write(root/"progress.json", report)
    write(root/"results.json", report)


if __name__ == "__main__":
    main()
