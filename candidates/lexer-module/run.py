"""One resident code path, separate pristine diagnostics, real native unwinding."""
from pathlib import Path
import json
import runpy
import struct
import shutil

HERE = Path(__file__).resolve().parent
callbacks = runpy.run_path(str(HERE.parent / "lexer-callbacks/run.py"))
derive = callbacks["shared"]
itr = callbacks["itr"]
lower = itr.lowering
projection = lower.projection
from inputs import FLAGS, FORK, STOCK, invoke, require, sha, write
from image import Image
import regions

PROFILE = ["-Cpanic=unwind" if f == "-Cpanic=abort" else f for f in FLAGS]
BODIES = sorted(derive["BODIES"] + callbacks["BODIES"])
KERNELS = list(derive["KERNELS"])
KERNELS.insert(KERNELS.index("requests"), "obligations")


def guards(d, args):
    projection.project(d, FORK, args, "diagnostic", trace=True)
    require((d / "diagnostic.qin").read_bytes() == (d / "QIN5.qin").read_bytes(),
            "profiler changed typed output")
    queries = projection.providers(d)
    for name, denied in (("thir", "thir_body"), ("mir", "mir_built"), ("loan", "mir_borrowck")):
        projection.project(d, FORK, args, name, fault="forbidden host query " + denied)
    return queries


def crossed(d, q):
    data = bytearray((d / "QIN5.qin").read_bytes())
    # Exchange two same-typed generic callback parameters owned by
    # different functions. All indices and lengths remain in bounds.
    a, b = [c for c in q.captures if c[0] in (30, 35)]
    require(a[3:7] == b[3:7] and a[2] != b[2], (a, b))
    stale = data.copy()
    offset = stale.index(struct.pack("<12I", *a))
    require(a[4] != a[6], a)
    struct.pack_into("<I", stale, offset+16, a[6])
    (d / "stale.qin").write_bytes(stale)
    for src, dst in ((a, b), (b, a)):
        encoded = struct.pack("<12I", *src)
        require(data.count(encoded) == 1, src)
        struct.pack_into("<I", data, data.index(encoded)+8, dst[2])
    (d / "crossed.qin").write_bytes(data)


def compare_loans(root, d, args, q, case):
    # No MIR, NLL or solution files are supplied to the object worker.
    invoke(d, "nll", [STOCK, *args, "-Znll-facts", "-Znll-facts-dir=" + str(d / "facts"),
           "-Zmir-include-spans=yes", "-Zdump-mir=nll", "-Zdump-mir-dir=" + str(d / "nll"),
           "--emit=metadata", "-o", d / "nll.rmeta"], code=int(case == "loan"))
    if case == "loan":
        original = root / "original/lexer"
        refs = lower.stock.thir(original, Image(original / "QIN5.qin"))
    else:
        refs = lower.stock.thir(d, q)
    by_name = {r["path"].replace("::", "-") for i, r in refs.items() if i != 9}
    row = regions.compare(root / "regions", d, by_name)
    if case == "original":
        require(row["counts"]["loans"] == 310, row)
    return row


def shared_then_mutable(root, dep):
    # This crosses a shared reference with a mutable borrow. The old
    # mutable-only selector cannot produce E0502. Require the CFG pass.
    d = root / "shared" / "lexer"
    args = itr.source(d, "original", dep)
    args[args.index("-Cpanic=abort")] = "-Cpanic=unwind"
    args[0] = shutil.copytree(args[0].parent, d.parent / "src") / "lib.rs"
    src = args[0].with_name("unescape.rs")
    old = "let mut chars = literal_text.chars();"
    itr.tokens.replace(src, old, old + " let held = &chars; let other = &mut chars;"
                       " held.as_str(); other.next();")
    projection.project(d, FORK, args, "QIN5")
    _, log = invoke(d, "invalid", [STOCK, *args, "--emit=metadata", "--error-format=json",
                    "-o", d / "stock.rmeta"], code=1)
    span = itr.tokens.native.guards.primary(log, "E0502", src)
    q = Image(d / "QIN5.qin")
    start, = [a for a, _, f, _ in q.files if q.text(f).endswith("/unescape.rs")]
    row = derive["reject"](root, d, "shared", "QIN5.qin", {502})
    require([v-start for v in q.nodes[row["gpu"]["at"]][3:5]] == span, (span, row))
    return dict(E0502=span, **row)


def verify_object(d, q, row):
    body = {b[0]: b for b in q.bodies}
    require(len(body) == 74 and set(body) - set(BODIES) == {9, 231, 269}, body.keys())
    exports = {s.split()[-1]: [int(x, 16) for x in s.split()[:2]]
               for s in row["symbols"] if " T " in s}
    names = {12: "gpu_cursor_new", 60: "gpu_token_new", 65: "gpu_iterator_next"}
    for i in BODIES:
        if i in derive["FUNCTIONS"]:
            names[i] = f"gpu_derive_{i}"
        elif i not in names:
            names[i] = "gpu_" + (f"closure_{i}" if i != body[i][2] else q.text(q.nodes[body[i][3]][8]))
    require(set(names.values()) == set(exports), set(names.values()) ^ set(exports))
    end = 0
    for start, n in sorted(exports.values()):
        require(n > 0 and start == end, (start, end, n))
        end += n
    require(end == 4*row["words"], end)
    relocs = (d / "gpu-reloc.out").read_text().splitlines()
    frames = [s.split()[4] for s in relocs if "R_AARCH64_PREL32" in s]
    require(len(frames) == 52 and set(frames) == {names[i] for i in itr.BODIES+callbacks["BODIES"]},
            frames)
    invoke(d, "frames", ["readelf", "-wf", d / "gpu.o"])
    require((d / "frames.out").read_text().count(" FDE cie=") == 52, "bad FDEs")
    return {i: [name, *exports[name]] for i, name in names.items()}


def execute(d, dep, mode, probe):
    exe = d / ("exe-" + mode)
    flags = (["--cfg", "pristine", "--extern", f"rustc_lexer={d}/librustc_lexer.rlib",
              "-L", f"dependency={dep.parent}"] if mode == "stock" else
             ["--extern", f"unicode_xid={dep}", f"-Clink-arg={d}/{mode}.o"])
    us, _ = invoke(d, mode + "-link", [STOCK, *PROFILE, HERE / "client.rs", *flags, "-o", exe])
    invoke(d, mode + "-run", ["timeout", "6", exe])
    data = (d / (mode + "-run.out")).read_bytes()
    require(data == (d / "stock-run.out").read_bytes(), (d, mode, "client differs"))
    rows = [json.loads(r) for r in data.splitlines()]
    catches, tokens, escapes = rows[:4], rows[4:-64], rows[-64:]
    require(all(r[:2] == [4, i] and len(r[2]) == 3 and r[3] == [1, 2, 3, 0]
                for i, r in enumerate(catches)), catches)
    require(len(tokens) == 89 and sum(bool(r[2]) for r in tokens) == 65, len(tokens))
    require([r[0] for r in escapes] == [3]*4 + [0]*10 + [1]*46 + [2]*4, len(escapes))
    traps = []
    if probe:
        for symbol in ["gpu_tokenize", "gpu_iterator_next", "gpu_advance_token", "gpu_strip_shebang",
                       "gpu_closure_30", "gpu_closure_35", "gpu_scan_escape"]:
            traps.append(itr.require_trap(exe, d / ("trap-" + symbol), symbol))
    return dict(link_us=us, binary=sha(exe.read_bytes()), stream=sha(data),
                panics=catches, events=[r[2] for r in escapes[-4:]], traps=traps)


def main():
    root, dep = derive["setup"](HERE, panic="unwind")
    diagnostic = root / "regions"
    diagnostic.mkdir()
    report = dict(solvers=lower.compile_workers(diagnostic, HERE / "regions.cu"))
    for case in ("original", "edited", "loan"):
        d = root / case / "lexer"
        args, row = callbacks["prepare"](d, case, dep, panic="unwind")
        q = Image(d / "QIN5.qin")
        report[case] = row
        for mode in ("cpu", "gpu"):
            result = row[mode] = itr.tokens.compile_graph(
                root, d, mode, error=499 if case == "loan" else 0, repeats=1 if case == "loan" else 12,
                bodies=BODIES, loan_file="/unescape.rs")
            if case == "loan":
                require(result["E0499"] == row["E0499"], row)
        if case == "loan":
            row["regions"] = compare_loans(root, d, args, q, case)
            continue
        require(row["gpu"]["sha"] == row["cpu"]["sha"], "different objects")
        row["instances"] = verify_object(d, q, row["gpu"])
        row["stock_rlib_us"], _ = invoke(d, "library", [STOCK, *args, "-o", d / "librustc_lexer.rlib"])
        row["clients"] = {m: execute(d, dep, m, case == "original" and m == "gpu")
                          for m in ("stock", "cpu", "gpu")}
        row["traits"] = derive["execute"](d, dep, False, profile=PROFILE)
        row["inventory"] = derive["inventory"](root, d, args, extra_escape_exprs=8 if case == "edited" else 0)
        phases = row["inventory"]["phases"]
        require(phases["built"]["resume"] == 59 and phases["ElaborateDrops"]["unwind_continue"] == 417,
                phases)
        row["regions"] = compare_loans(root, d, args, q, case)
        if case == "original":
            row["lexical"] = projection.stock_check(q, (d / "stock-thir.out").read_text())
            row["providers"] = guards(d, args)
            crossed(d, q)
            reject = derive["reject"]
            row["crossed"] = reject(root, d, "swap", "crossed.qin", {20})
            row["stale"] = reject(root, d, "capture", "stale.qin", {95})
            row["missing"] = reject(root, d, "missing", "QIN5.qin", {404}, "--missing")
            shutil.copyfile(d / "QIN5.qin", d / "wrong.qin")
            itr.tokens.native.guards.distort_core(d / "wrong.qin", "unicode_xid")
            row["wrong"] = reject(root, d, "xid", "wrong.qin", {95})
            row["profile"] = itr.tokens.native.profile(root, d, row["gpu"], KERNELS)
        write(root / "progress.json", report)
    report["shared"] = shared_then_mutable(root, dep)
    a, b = [report[c] for c in ("original", "edited")]
    require(a["gpu"]["sha"] != b["gpu"]["sha"] and
            a["clients"]["gpu"]["panics"][1] != b["clients"]["gpu"]["panics"][1],
            "byte callback edit did not change observable behavior before panic")
    write(root / "results.json", report)


if __name__ == "__main__":
    main()
