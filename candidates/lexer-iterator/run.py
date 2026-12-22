"""One real typed iterator graph, with an independent stock metadata and execution oracle."""
from collections import defaultdict
import importlib.util
import json
import os
from pathlib import Path
import shutil
from statistics import median
import tempfile

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("tokens", HERE.parent / "lexer-token/run.py")
tokens = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tokens)
from inputs import FLAGS, FORK, STOCK, control, invoke, require, sha, unicode_source, write
from image import Image
from probe import require_trap

lowering = tokens.native.lowering
BODIES = sorted([*tokens.BODIES, 63, 65])
EDIT = ("if input.is_empty() {", "if input.len() <= 1 {")
BOUND = ("Iterator<Item = Token> + '_", "Iterator<Item = Token> + 'static")


def inventory(d, args, edited):
    graph = tokens.inventory(d, args)
    image = Image(d / "QIN5.qin")
    raw = (d / "stock-thir.out").read_text()
    stock = lowering.stock.thir(d, image)
    facts = lowering.projection.stock_check(image, raw, expected_scopes=2161 if edited else 2159)
    root, = [i for i, v in stock.items() if v["path"] == "tokenize"]
    closure, = [i for i, v in stock.items() if v["path"] == "tokenize::{closure#0}"]
    require((root, closure) == (63, 65), (root, closure))
    capture, = [c for c in image.captures if c[0] == closure]
    binding = image.nodes[capture[2]]
    require(capture[3] == 4 and binding[0] == root and image.text(binding[8]) == "input", capture)
    lifetime = [n[9] for n in image.nodes if n[0] == root and image.text(n[6]) == "Lifetime"]
    require(len(lifetime) == 2 and lifetime[0] == lifetime[1] != 0xffffffff, lifetime)
    body = raw.split("DefId(0:65 ~", 1)[0]
    require("std::iter::FromFn<Closure(" in body and
            "ty: &'{erased} mut Closure(DefId(0:65 ~" in raw, "expected mutable closure")
    calls = {i: sorted(c["target"] for c in stock[i]["calls"].values()) for i in (root, closure)}
    require(calls == {root: [(2, 10859)], closure: [(0, 62), (2, 40958),
                                                     (2, 48189 if edited else 48190)]}, calls)
    graph["graph"][root] = dict(path=stock[root]["path"], closure=closure, imports=calls[root])
    graph["graph"][closure] = dict(path=stock[closure]["path"], local=[62], imports=calls[closure][1:])
    count = sum(n[0] == root and image.text(n[6]) == "Expr" for n in image.nodes)
    require(count == (27 if edited else 25) and sorted(graph["graph"]) == BODIES, count)
    graph["expressions"] += count
    graph["targets"] = sorted(set(graph["targets"] + calls[root] + calls[closure][1:]))
    return dict(graph, stock=facts, moved=capture, lifetime=lifetime)


def execute(d, mode, dep):
    exe = d / ("exe-" + mode)
    flags = (["--cfg", "pristine", "--extern", f"rustc_lexer={d}/librustc_lexer.rlib",
              "-L", f"dependency={dep.parent}"] if mode == "stock" else
             ["--extern", f"unicode_xid={dep}", f"-Clink-arg={d}/{mode}.o"])
    us, _ = invoke(d, mode + "-link", [STOCK, *FLAGS, HERE / "caller.rs", *flags, "-o", exe])
    invoke(d, mode + "-run", ["timeout", "4", exe])
    stream = (d / (mode + "-run.out")).read_bytes()
    require(stream == (d / "stock-run.out").read_bytes(), (d, mode, "token stream differs"))
    streams = defaultdict(list)
    for line in stream.splitlines():
        pair, index, row = json.loads(line)
        require(not row or (len(row) == 1 and len(row[0]) == 7), row)
        streams[pair, index].append(row)
    require(len(streams) == 12 and all(rows[-2:] == [[], []] for rows in streams.values()), streams)
    times = []
    for i in range(6):
        tag = f"{mode}-runtime-{i}"
        times.append(invoke(d, tag, ["timeout", "5", exe, "2048"])[0])
        checksum = (d / (tag + ".out")).read_text()
        require(checksum == (d / "stock-runtime-0.out").read_text() and int(checksum), checksum)
    result = dict(link_us=us, binary=sha(exe.read_bytes()), bytes=exe.stat().st_size,
                  stream=sha(stream), tokens=len(stream.splitlines()) - 24, checksum=checksum.strip(),
                  runtime_us=times, median_us=median(times[1:]))
    if mode == "gpu":
        result["traps"] = [require_trap(exe, d / ("trap-" + s), s)
                           for s in ("gpu_tokenize", "gpu_iterator_next", "gpu_first_token",
                                     "gpu_advance_token", "gpu_xid_start", "gpu_xid_continue")]
    return result


def source(d, case, dep):
    d.mkdir(parents=True)
    lib = tokens.edited_source(d, "loan" if case == "loan" else "original")
    if case in ("edited", "bound", "borrowed"):
        lib = shutil.copytree(lib.parent, d.parent / "src") / "lib.rs"
        changes = dict(edited=EDIT, bound=BOUND, borrowed=("from_fn(move ||", "from_fn(||"))
        tokens.replace(lib, *changes[case])
    return [lib, "--crate-name=rustc_lexer", "--edition=2018", *FLAGS[1:],
            "--extern", f"unicode_xid={dep}", "--crate-type=lib"]


def prepare(d, case, dep, *, args=None):
    if args is None:
        args = source(d, case, dep)
    lib = args[0]
    projection = lowering.projection.project(d, FORK, args, "QIN5")
    row = dict(source={f.name: sha(f.read_bytes()) for f in lib.parent.glob("*.rs")},
               projection=projection, image=sha((d / "QIN5.qin").read_bytes()))
    if case in ("loan", "bound"):
        _, log = invoke(d, "stock", [STOCK, *args, "--error-format=json", "--emit=metadata",
                                      "-o", d / "unexpected.rmeta"], code=1)
        if case == "loan":
            row["E0499"] = tokens.native.guards.primary(log, "E0499", lib)
        else:
            require("lifetime may not live long enough" in log, log[:900])
        return row
    row["oracle"] = inventory(d, args, case == "edited")
    libfile = d / "librustc_lexer.rlib"
    row["stock_rlib_us"], _ = invoke(d, "library", [STOCK, *args, "-o", libfile])
    _, msg = invoke(d, "escape", [STOCK, *FLAGS, HERE / "escape.rs", "--extern",
                                  f"rustc_lexer={libfile}", "-L", f"dependency={dep.parent}",
                                  "-o", d / "invalid"], code=1)
    require("E0597" in msg and not (d / "invalid").exists(), msg)
    row["stock"] = execute(d, "stock", dep)
    return row


def measure(root, d, row, case):
    import random

    rng = random.Random(101)
    pairs = row["pairs"] = []
    for trial in range(3):
        work = d if not trial else d / f"repeat-{trial}"
        if trial:
            work.mkdir()
            shutil.copyfile(d / "QIN5.qin", work / "QIN5.qin")
        group = {}
        for mode in rng.sample(["cpu", "gpu"], 2):
            sample = group[mode] = tokens.compile_graph(root, work, mode, repeats=9, bodies=BODIES)
            require(sample["arena_bytes"] > sample["upload_bytes"], sample["arena_bytes"])
        pairs.append(group)
    require(len({s["sha"] for pair in pairs for s in pair.values()}) == 1, "object differs")
    for mode in ("cpu", "gpu"):
        row[mode] = dict(client=execute(d, mode, dep=root / "libunicode_xid.rlib"),
                         warm_us=median(p[mode]["warm_us"] for p in pairs),
                         process_us=median(p[mode]["cold_wall_us"] for p in pairs))
        row[mode]["to_object_us"] = row["projection"]["process_us"] + row[mode]["process_us"]
        if case == "original":
            row[mode]["missing"] = tokens.compile_graph(root, d, mode, "--missing", 404)
            row[mode]["all"] = tokens.compile_graph(root, d, mode, "--all", 95)
            row[mode]["not_emitted"] = sorted(set(b[0] for b in Image(d / "QIN5.qin").bodies)
                                               - set(BODIES) - {9})
    print(case, [(m, row[m]["warm_us"], row[m]["to_object_us"]) for m in ("cpu", "gpu")])


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="lexer-iterator-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    info["workers"] = lowering.compile_workers(root, HERE / "worker.cu")
    os.sched_setaffinity(0, {6})
    info["cpu"] = sorted(os.sched_getaffinity(0))
    write(root / "identity.json", info)
    dep = root / "libunicode_xid.rlib"
    cost, _ = invoke(root, "dep", [STOCK, "--edition=2015", "--crate-name=unicode_xid",
        "--crate-type=lib", "-O", "-Cpanic=abort", "-Cembed-bitcode=no", "--cfg",
        'feature="default"', unicode_source("unicode-xid", "0.2.6"), "-o", dep])
    report = dict(dependency=sha(dep.read_bytes()), dependency_us=cost)
    for case in ("original", "edited", "bound", "loan"):
        d = root / case / "lexer"
        row = report[case] = prepare(d, case, dep)
        if case in ("bound", "loan"):
            for mode in ("cpu", "gpu"):
                code = 499 if case == "loan" else 95
                result = row[mode] = tokens.compile_graph(root, d, mode, error=code)
                if case == "loan":
                    require(result["E0499"] == row["E0499"], row)
                else:
                    require(result["owner"] == 63, result)
        else:
            measure(root, d, row, case)
        write(root / "progress.json", report)
    a, b = report["original"], report["edited"]
    require(a["stock"]["tokens"] > b["stock"]["tokens"] and
            a["pairs"][0]["gpu"]["sha"] != b["pairs"][0]["gpu"]["sha"], "closure edit had no effect")
    report["device"] = tokens.native.profile(root, root / "original/lexer", a["pairs"][0]["gpu"],
                                             tokens.KERNELS)
    write(root / "results.json", report)
    print("verified", a["stock"]["tokens"], b["stock"]["tokens"], report["device"]["kernel_us"])


if __name__ == "__main__":
    main()
