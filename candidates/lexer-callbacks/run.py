"""Measure resident escape graph compilation and compare independent linked clients."""
import json
from pathlib import Path
import runpy
import shutil

HERE = Path(__file__).resolve().parent
shared = runpy.run_path(str(HERE.parent / "lexer-derives/run.py"))
itr = shared["itr"]
native = itr.tokens.native
from inputs import FLAGS, FORK, STOCK, invoke, require, sha, write

BODIES = shared["ESCAPES"]
KERNELS = ["mirrorSites", "resolvePlaces", "lowerBodies", "visit", "collect", "dependencies",
           "select", "sizeBodies", "linkObject", "encode"]


def prepare(d, case, dep, *, panic="abort"):
    args = itr.source(d, "original", dep)
    args[args.index("-Cpanic=abort")] = f"-Cpanic={panic}"
    if case != "original":
        args[0] = shutil.copytree(args[0].parent, d.parent / "src") / "lib.rs"
        src = args[0].with_name("unescape.rs")
        if case == "edited":
            itr.tokens.replace(src, "callback(range, char.map(byte_from_char))",
                               "callback(range.start + 1..range.end + 1, char.map(byte_from_char))")
        elif case == "loan":
            old = "let mut chars = literal_text.chars();"
            itr.tokens.replace(src, old, old + " let held = &mut chars; let second = &mut chars;"
                                               " held.next(); second.next();")
        else:
            raise ValueError(case)
    row = dict(projection=itr.lowering.projection.project(d, FORK, args, "QIN5"),
               source={p.name: sha(p.read_bytes()) for p in args[0].parent.glob("*.rs")},
               input=sha((d / "QIN5.qin").read_bytes()))
    if case == "loan":
        _, log = invoke(d, "invalid", [STOCK, *args, "--emit=metadata", "--error-format=json",
                        "-o", d / "stock.rmeta"], code=1)
        row["E0499"] = native.guards.primary(log, "E0499", src)
    return args, row


def execute(d, mode, dep):
    exe = d / ("exe-" + mode)
    flags = (["--cfg", "pristine", "--extern", f"rustc_lexer={d}/librustc_lexer.rlib",
              "-L", f"dependency={dep.parent}"] if mode == "stock" else [f"-Clink-arg={d}/{mode}.o"])
    us, _ = invoke(d, mode + "-link", [STOCK, *FLAGS, HERE / "client.rs", *flags, "-o", exe])
    invoke(d, mode + "-run", ["timeout", "4", exe])
    stream = (d / (mode + "-run.out")).read_bytes()
    require(stream == (d / "stock-run.out").read_bytes(), (d, mode, "callback result differs"))
    rows = [json.loads(s) for s in stream.splitlines()]
    require([r[0] for r in rows] == [3]*4 + [0]*10 + [1]*46 + [2]*4, "incomplete probe")
    require(all(i == r[1] and r[2] == len(r[4]) == r[5][-1] > 0 and len(r[5]) == 46
                for i, r in enumerate(rows[-4:])), rows[-4:])
    return dict(link_us=us, sha=sha(exe.read_bytes()), stream=sha(stream),
                events=[r[2] for r in rows[-4:]], checksums=[r[3] for r in rows[-4:]])


def check_changes(root, report):
    a, b = [report[c]["gpu"] for c in ("original", "edited")]
    require(a["sha"] != b["sha"], "unchanged object")
    def rows(case):
        path = root / case / "lexer/gpu-run.out"
        return [json.loads(r) for r in path.read_text().splitlines()]
    original, edited = rows("original"), rows("edited")
    before, after = original[-3], edited[-3]
    require(original[:-3] == edited[:-3] and original[-2:] == edited[-2:]
            and before[:3] == after[:3] and before[3] != after[3] and before[5] == after[5]
            and after[4] == [[s+1, e+1, v, err] for s, e, v, err in before[4]], "edit mismatch")


def main():
    root, dep = shared["setup"](HERE)
    report = {}
    for case in ("original", "edited", "loan"):
        d = root / case / "lexer"
        args, row = prepare(d, case, dep)
        report[case] = row
        for mode in ("cpu", "gpu"):
            result = row[mode] = itr.tokens.compile_graph(
                root, d, mode, error=499 if case == "loan" else 0, repeats=1 if case == "loan" else 12,
                bodies=BODIES, imports=set(), loan_file="/unescape.rs")
            if case == "loan":
                require(result["E0499"] == row["E0499"], row)
            if case == "original":
                row[mode + "_missing"] = itr.tokens.compile_graph(root, d, mode, "--missing", 404)
        if case == "loan":
            continue
        require(row["gpu"]["sha"] == row["cpu"]["sha"], "object mismatch")
        row["inventory"] = shared["inventory"](root, d, args, extra_escape_exprs=8 if case == "edited" else 0)
        row["stock_rlib_us"], _ = invoke(d, "library", [STOCK, *args, "-o", d / "librustc_lexer.rlib"])
        row["clients"] = {m: execute(d, m, dep) for m in ("stock", "cpu", "gpu")}
        if case == "original":
            symbols = [s.split()[-1] for s in row["gpu"]["symbols"] if " T " in s]
            row["traps"] = [itr.require_trap(d / "exe-gpu", d / ("trap-" + s), s) for s in symbols]
            row["profile"] = native.profile(root, d, row["gpu"], KERNELS)
        write(root / "progress.json", report)
    check_changes(root, report)
    write(root / "results.json", report)


if __name__ == "__main__":
    main()
