"""Fresh first_token projections, independent stock callers and native execution probes."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
from statistics import median
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-native"))
spec = importlib.util.spec_from_file_location("native", HERE.parent / "lexer-native/run.py")
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)
from inputs import invoke, write, STOCK, FORK, require, control, sha, FLAGS, unicode_source
from image import Image
from probe import require_trap

KERNELS = [*native.KERNELS[:4], "collect", *native.KERNELS[4:]]
BODIES = [*range(12, 19), 60, 62, 66, 67, 68, *range(70, 85)]
IMPORTS = {"gpu_xid_start", "gpu_xid_continue"}
MUTATIONS = {"pattern", "value"}


def replace(p, old, new):
    text = p.read_text()
    require(old in text, (p, old))
    p.write_text(text.replace(old, new, 1))


def edited_source(d, case):
    lib = unicode_source("rustc_lexer", "0.1.0")
    if case == "original":
        return lib
    lib = shutil.copytree(lib.parent, d.parent / "src") / "lib.rs"
    if case == "loan":
        replace(lib, "Cursor::new(input).advance_token()",
                "let mut c = Cursor::new(input); let a = &mut c; let b = &mut c; a.bump(); b.advance_token()")
        return lib
    cursor = lib.with_name("cursor.rs")
    replace(cursor, r"const EOF_CHAR: char = '\0';", "const EOF_CHAR: char = '/';")
    # Independently revert the ordinary value or just one pattern, leaving
    # every other use of the changed sentinel intact.
    if case == "value":
        replace(cursor, "unwrap_or(EOF_CHAR)", r"unwrap_or('\0')")
    if case == "pattern":
        replace(lib, "EOF_CHAR if self.is_eof() => break,", r"'\0' if self.is_eof() => break,")
    return lib


def inventory(d, args):
    invoke(d, "stock-thir", [STOCK, *args, "-Zunpretty=thir-tree"])
    q = Image(d / "QIN5.qin")
    stock = native.lowering.stock.thir(d, q)
    root, = [k for k, row in stock.items() if row["path"] == "first_token"]
    queue = [root]
    graph = {}
    while queue:
        owner = queue.pop()
        if owner in graph:
            continue
        row = stock[owner]
        targets = {v["target"] for v in row["calls"].values()}
        local = sorted(t for c, t in targets if not c)
        queue.extend(local)
        graph[owner] = dict(path=row["path"], local=local,
                            imports=sorted((c, t) for c, t in targets if c))
    require(sorted(graph) == BODIES, graph)
    foreign = {t for row in graph.values() for t in row["imports"]}
    require(len(foreign) == 16 and {t for t in foreign if t[0] != 2} == {(20, 19), (20, 20)}, foreign)
    expressions = sum(n[0] in graph and q.text(n[6]) == "Expr" for n in q.nodes)
    require(expressions == 1018 and stock[9]["path"] == "cursor::EOF_CHAR", expressions)
    refs = [(n[0], q.text(n[6])) for n in q.nodes
            if n[0] in graph and n[10:13] == (1, 0, 9) and q.text(n[6]) in ("Expr", "PatExpr")]
    require(sorted(refs) == [(14, "Expr"), (71, "PatExpr"), (78, "PatExpr"), (79, "PatExpr")], refs)
    return dict(graph=graph, targets=sorted(foreign), expressions=expressions, constant=refs)


def prepare(d, case, dep):
    d.mkdir(parents=True)
    lib = edited_source(d, case)
    args = [lib, "--crate-name=rustc_lexer", "--edition=2018", *FLAGS[1:],
            "--extern", f"unicode_xid={dep}", "--crate-type=lib"]
    projection = native.lowering.projection.project(d, FORK, args, "QIN5")
    row = dict(source={f.name: sha(f.read_bytes()) for f in lib.parent.glob("*.rs")},
               projection=projection, image=sha((d / "QIN5.qin").read_bytes()))
    if case == "loan":
        _, log = invoke(d, "stock", [STOCK, *args, "--error-format=json", "--emit=metadata",
                        "-o", d / "unexpected.rmeta"], code=1)
        row["E0499"] = native.guards.primary(log, "E0499", lib)
        return row
    if case not in MUTATIONS:
        row["oracle"] = inventory(d, args)
    archive = d / "librustc_lexer.rlib"
    row["full_stock_rlib_us"], _ = invoke(d, "library", [STOCK, *args, "-o", archive])
    row["stock"] = client(d, case, "stock", dep)
    return row


def client(d, case, mode, dep):
    exe = d / ("exe-" + mode)
    flags = (["--cfg", "pristine", "--extern", f"rustc_lexer={d}/librustc_lexer.rlib",
              "-L", f"dependency={dep.parent}"] if mode == "stock" else
             ["--extern", f"unicode_xid={dep}", f"-Clink-arg={d}/{mode}.o"])
    us, _ = invoke(d, mode + "-link", [STOCK, *FLAGS, HERE / "caller.rs", *flags, "-o", exe])
    row = dict(link_us=us, binary=sha(exe.read_bytes()), bytes=exe.stat().st_size)
    if case == "pattern":
        # The stale pattern loops at EOF because lookahead returns slash.
        invoke(d, mode + "-run", ["timeout", "0.5s", exe, "1", "//abc"], code=124)
        row["timeout"] = True
        return row
    if case == "value":
        invoke(d, mode + "-run", ["timeout", "2s", exe, "1", "/"])
        row["value"] = json.loads((d / (mode + "-run.out")).read_text())
        require(row["value"] == [31, 0, 0, 0, 0, 0, 1], row)
        return row
    invoke(d, mode + "-run", ["timeout", "3s", exe])
    rows = list(map(json.loads, (d / (mode + "-run.out")).read_text().splitlines()))
    require(len(rows) == 71 and all(len(r) == 7 for r in rows), rows)
    if mode == "stock" and case == "original":
        require({r[0] for r in rows} == set(range(35)) and
                {r[1] for r in rows if r[0] == 5} == set(range(8)), rows)
    if mode != "stock":
        expected = list(map(json.loads, (d / "stock-run.out").read_text().splitlines()))
        require(rows == expected, [(i, s, g) for i, (s, g) in enumerate(zip(expected, rows)) if s != g][:6])
    times = []
    for i in range(6):
        tag = f"{mode}-runtime-{i}"
        times.append(invoke(d, tag, [exe, "1024"])[0])
        checksum = (d / (tag + ".out")).read_text()
        require(checksum.strip().isdigit() and int(checksum) and
                checksum == (d / "stock-runtime-0.out").read_text(), checksum)
    row.update(result=rows, checksum=checksum.strip(), runtime_us=times, median_us=median(times[1:]))
    if mode == "gpu":
        row["traps"] = [require_trap(exe, d / ("trap-" + s), s)
                        for s in ("gpu_first_token", "gpu_advance_token", "gpu_bump", "gpu_number",
                                  "gpu_xid_start", "gpu_xid_continue")]
    return row


def compile_graph(root, d, mode, option="", error=0, repeats=1, *, bodies=BODIES,
                  imports=IMPORTS, loan_file="/lib.rs"):
    tag = mode + option
    obj = d / (tag + ".o")
    path = d / "QIN5.qin"
    cmd = [root / mode, path, obj, str(repeats)]
    wall, _ = invoke(d, tag, [*cmd, *([option] if option else [])], code=int(bool(error)))
    row = json.loads((d / (tag + ".out")).read_text())
    row.update(wall_us=wall)
    require(row["error"] == error and obj.exists() == (not error)
            and len(row["samples_us"]) == repeats and row["upload_bytes"] == path.stat().st_size, row)
    if error:
        require(row["output_bytes"] == 0, row)
        if error == 499:
            q = Image(path)
            start, = [a for a, _, f, _ in q.files if q.text(f).endswith(loan_file)]
            row["E0499"] = [v - start for v in q.nodes[row["at"]][3:5]]
        return row
    require(sorted(row["bodies"]) == bodies and row["output_bytes"] == obj.stat().st_size, row)
    invoke(d, tag + "-symbols", ["nm", "-S", obj])
    symbols = (d / (tag + "-symbols.out")).read_text().splitlines()
    exports = [s.split()[-1] for s in symbols if " T " in s]
    require(len(set(exports)) == len(exports) == len(bodies)
            and {s.split()[-1] for s in symbols if " U " in s} == imports, symbols)
    invoke(d, tag + "-reloc", ["readelf", "-rW", obj])
    calls = (d / (tag + "-reloc.out")).read_text().splitlines()
    require(sorted(line.split()[4] for line in calls if "R_AARCH64_CALL26" in line)
            == sorted(imports), calls)
    row.update(sha=sha(obj.read_bytes()), symbols=symbols)
    if repeats > 1:
        cold = d / ("cold-" + tag + ".o")
        row["cold_wall_us"], _ = invoke(d, "cold-" + tag, [cmd[0], path, cold, "1"])
        require(cold.read_bytes() == obj.read_bytes(), "one-shot code changed")
        row["cold"] = json.loads((d / ("cold-" + tag + ".out")).read_text())
        row["warm_us"] = median(row["samples_us"][1:])
        print(d.parent.name, mode, row["cold_wall_us"], row["warm_us"], row["sha"], flush=True)
    return row


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="lexer-token-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    info["workers"] = native.lowering.compile_workers(root, HERE / "worker.cu")
    os.sched_setaffinity(0, {6})
    info["cpu"] = sorted(os.sched_getaffinity(0))
    write(root / "identity.json", info)
    dep = root / "libunicode_xid.rlib"
    cost, _ = invoke(root, "dep", [STOCK, "--edition=2015", "--crate-name=unicode_xid",
        "--crate-type=lib", "-O", "-Cpanic=abort", "-Cembed-bitcode=no", "--cfg",
        'feature="default"', unicode_source("unicode-xid", "0.2.6"), "-o", dep])
    report = dict(dependency=sha(dep.read_bytes()), dependency_us=cost)
    for case in ("original", "edited", "loan", "value", "pattern"):
        d = root / case / "lexer"
        row = report[case] = prepare(d, case, dep)
        for mode in ("cpu", "gpu"):
            if case == "loan":
                result = row[mode] = compile_graph(root, d, mode, error=499)
                require(result["E0499"] == row["E0499"], row)
                continue
            result = row[mode] = compile_graph(root, d, mode, repeats=1 if case in MUTATIONS else 12)
            result["client"] = client(d, case, mode, dep)
            if case == "original":
                row[mode + "_missing"] = compile_graph(root, d, mode, "--missing", 404)
                row[mode + "_all"] = compile_graph(root, d, mode, "--all", 95)
        if case != "loan":
            require(row["cpu"]["sha"] == row["gpu"]["sha"], "CPU and GPU object mismatch")
        write(root / "progress.json", report)
    a, b = report["original"], report["edited"]
    changes = [(i, x, y) for i, (x, y) in enumerate(zip(a["stock"]["result"], b["stock"]["result"])) if x != y]
    require(changes == [(0, [31, 0, 0, 0, 0, 0, 1], [0, 0, 0, 0, 0, 0, 1])]
            and a["stock"]["checksum"] != b["stock"]["checksum"], changes)
    require(len({report[k]["gpu"]["sha"] for k in ("original", "edited", "pattern", "value")}) == 4,
            "sentinel changes did not produce four distinct objects")
    for crate in ("core", "unicode_xid"):
        d = root / ("wrong-" + crate)
        d.mkdir()
        path = d / "QIN5.qin"
        shutil.copyfile(root / "original/lexer/QIN5.qin", path)
        native.guards.distort_core(path, crate)
        report[crate] = {m: compile_graph(root, d, m, error=95) for m in ("cpu", "gpu")}
    report["device"] = native.profile(root, root / "original/lexer", a["gpu"], KERNELS)
    write(root / "results.json", report)
    print("verified", changes, "kernel µs", report["device"]["kernel_us"])


if __name__ == "__main__":
    main()
