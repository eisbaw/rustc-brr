"""One typed submission for the generated methods and the iterator."""
from collections import Counter
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import struct
import tempfile

HERE = Path(__file__).resolve().parent
itr = runpy.run_path(str(HERE.parent / "iterator-infer/run.py"))["itr"]
from inputs import FLAGS, FORK, STOCK, control, invoke, require, sha, unicode_source, write
from image import Image

lower = itr.lowering
GENERATED = [129, 132, 144, 147, 223, 226, 229, 231, 233, 235, 261, 264, 267,
             269, 271, 273, 285, 288, 291, 294, 296]
FUNCTIONS = sorted(set(GENERATED) - {231, 269})
BODIES = sorted(itr.BODIES + FUNCTIONS)
ESCAPES = [22, 23, 24, 26, 27, 28, 30, 31, 33, 35, 37, 38, 39, 40, 41, 42, 43, 45, 46, 47, 49, 50, 61]
KERNELS = list(itr.tokens.KERNELS)
KERNELS.insert(KERNELS.index("sizeBodies"), "verifyFixups")
KERNELS.extend(["deriveBodies", "assembleDerives"])


def prepare(d, case, dep):
    args = itr.source(d, "original", dep)
    if case != "original":
        args[0] = shutil.copytree(args[0].parent, d.parent / "src") / "lib.rs"
        src = args[0].with_name("unescape.rs")
        if case == "renamed":
            text, n = re.subn(r"\bByteStr\b", "ByteString", src.read_text())
            require(n == 5, n)
            src.write_text(text)
        elif case == "removed":
            itr.tokens.replace(src, "#[derive(Debug, Clone, Copy)]", "#[derive(Clone, Copy)]")
    row = lower.projection.project(d, FORK, args, "QIN5")
    row["source"] = {p.name: sha(p.read_bytes()) for p in args[0].parent.glob("*.rs")}
    row["input"] = sha((d / "QIN5.qin").read_bytes())
    return args, row


def inventory(root, d, args, *, extra_escape_exprs=0):
    # Diagnostic replay only. Compare the shared lowering used before
    # instruction selection with pristine THIR and two independent MIR dumps.
    lir = d / "typed.lir"
    invoke(d, "lower", [root / "mir", d / "QIN5.qin", lir, "1"])
    q = Image(d / "QIN5.qin")
    lower.reference(d, args)
    refs = lower.stock.collect(d, q)
    phases = {}
    for phase in ("built", "ElaborateDrops"):
        counts = Counter()
        for ref in refs.values():
            if phase in ref:
                counts.update(ref[phase]["counts"])
        phases[phase] = counts
    result = lower.verify.compare(lower.verify.Module(lir), q, refs, lower.stock.variants(d))
    write(d / "lowering.json", result)
    summary = result["summary"]
    require([summary[k] for k in ("lowered", "expressions", "calls", "issues", "built_differences",
                                  "ElaborateDrops_differences")] ==
            [74, 2190 + extra_escape_exprs, 417, 0, 0, 0], summary)
    details = {}
    for family, bodies, expected in (("derive", GENERATED, (21, 21, 527, 103)),
                                     ("iterator", [9, *itr.BODIES], (30, 29, 1044, 192)),
                                     ("escape", ESCAPES, (23, 17, 619 + extra_escape_exprs, 122))):
        counts = len(bodies), len({b[2] for b in q.bodies if b[0] in bodies}), sum(
            n[0] in bodies and q.text(n[6]) == "Expr" for n in q.nodes), sum(
            len(refs[b]["calls"]) for b in bodies)
        require(counts == expected, counts)
        details[family] = dict(counts=counts, owners={
            i: dict(path=refs[i]["path"], targets=[v["target"] for v in refs[i]["calls"].values()],
                    values=result["owners"][i]["values"]) for i in bodies})
    methods = Counter(v["path"].split("::")[-1] for v in details["derive"]["owners"].values())
    require(methods == dict(fmt=5, clone=4, eq=4, assert_fields_are_eq=2, cmp=3, partial_cmp=3), methods)
    return dict(details, methods=methods, summary=summary, phases=phases)


def stale_field(d):
    # Change just one name on a generated pattern in the typed input.
    path = d / "QIN5.qin"
    q = Image(path)
    fields = [i for i, n in enumerate(q.nodes) if n[0] == 264 and q.text(n[6]) == "PatField"]
    a, b = fields[:2]
    require([q.text(q.nodes[j][8]) for j in (a, b)] == ["base", "empty_int"], fields)
    data = bytearray(path.read_bytes())
    offset = 44 + 20*(len(q.crates) + len(q.owners)) + 64*a + 4*8
    require(struct.unpack_from("<I", data, offset)[0] == q.nodes[a][8], offset)
    struct.pack_into("<I", data, offset, q.nodes[b][8])
    (d / "stale.qin").write_bytes(data)


def reject(root, d, tag, image, error, *options):
    results = {}
    for mode in ("cpu", "gpu"):
        out = d / (tag + "-" + mode + ".o")
        invoke(d, out.stem, [root / mode, d / image, out, "1", *options], code=1)
        row = json.loads(out.with_suffix(".out").read_text())
        require(row["error"] in error and not out.exists(), row)
        results[mode] = {k: row[k] for k in ("error", "at", "owner")}
    require(results["gpu"] == results["cpu"], results)
    return results


def execute(d, dep, renamed, *, profile=FLAGS):
    lib = d / "librustc_lexer.rlib"
    exe = d / "exe-derives"
    flags = ["--cfg", "changed"] if renamed else []
    link, _ = invoke(d, "client", [STOCK, *profile, HERE / "client.rs", *flags,
        "--extern", f"rustc_lexer={lib}", "--extern", f"unicode_xid={dep}", "-L",
        f"dependency={dep.parent}", f"-Clink-arg={d / 'gpu.o'}", "-o", exe])
    invoke(d, "derived", ["timeout", "8", exe])
    cases = (d / "derived.out").read_text().splitlines()
    require(len(cases) == 209 and cases[24] == ("ByteString" if renamed else "ByteStr"),
            (len(cases), cases[:25]))
    traps = []
    if not renamed:
        for i in FUNCTIONS:
            symbol = f"gpu_derive_{i}"
            traps.append(itr.require_trap(exe, d / ("trap-" + symbol), symbol))
    return dict(link_us=link, cases=len(cases), traps=traps, binary=sha(exe.read_bytes()),
                render=sha((d / "derived.out").read_bytes()))


def setup(candidate, *, panic="abort", worker_subdir=None, worker_source=None):
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix=candidate.name + "-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    workers = root
    if worker_subdir:
        workers = root / worker_subdir
        workers.mkdir()
    info["workers"] = lower.compile_workers(workers, worker_source or candidate / "worker.cu")
    mir = root / "mir"
    invoke(root, "build-mir", ["/usr/local/cuda/bin/nvcc", "-ccbin", "/usr/bin/g++", "-arch=sm_121",
        "-O3", "-std=c++17", "-Xcompiler", "-fno-strict-aliasing", lower.HERE / "worker.cu", "-o", mir],
        extra=dict(PATH="/usr/local/cuda/bin:/usr/bin:/bin"))
    info["mir"] = sha(mir.read_bytes())
    dep = root / "libunicode_xid.rlib"
    invoke(root, "dep", [STOCK, "--edition=2015", "--crate-name=unicode_xid", "--crate-type=lib",
           "-O", f"-Cpanic={panic}", "-Cembed-bitcode=no", "--cfg", 'feature="default"',
           unicode_source("unicode-xid", "0.2.6"), "-o", dep])
    info["dependency"] = sha(dep.read_bytes())
    os.sched_setaffinity(0, {6})
    info["cpu"] = sorted(os.sched_getaffinity(0))
    write(root / "identity.json", info)
    return root, dep


def main():
    root, dep = setup(HERE)
    report = {}
    for case in ("original", "renamed", "removed"):
        d = root / case / "lexer"
        args, row = prepare(d, case, dep)
        report[case] = row
        if case == "removed":
            row["removed"] = reject(root, d, "removed", "QIN5.qin", {404, 95})
            continue
        for mode in ("cpu", "gpu"):
            row[mode] = itr.tokens.compile_graph(root, d, mode, repeats=12, bodies=BODIES)
        require(row["gpu"]["sha"] == row["cpu"]["sha"], "changed object")
        row["inventory"] = inventory(root, d, args)
        row["stock_rlib_us"], _ = invoke(d, "library", [STOCK, *args, "-o", d / "librustc_lexer.rlib"])
        row["stock"] = itr.execute(d, "stock", dep)
        row["iterator"] = itr.execute(d, "gpu", dep)
        row["traits"] = execute(d, dep, case == "renamed")
        if case == "original":
            stale_field(d)
            row["stale"] = reject(root, d, "field", "stale.qin", {95})
            row["missing"] = reject(root, d, "missing", "QIN5.qin", {404}, "--missing")
            row["profile"] = itr.tokens.native.profile(root, d, row["gpu"], KERNELS)
        print(case, row["traits"]["cases"], row["iterator"]["tokens"],
              row["cpu"]["warm_us"], row["gpu"]["warm_us"], flush=True)
        write(root / "progress.json", report)
    require(report["original"]["gpu"]["sha"] != report["renamed"]["gpu"]["sha"], "stale object")
    write(root / "results.json", report)


if __name__ == "__main__":
    main()
