"""TASK-066. Run on GX10 after just build, control and measureme setup."""

import collections
import hashlib
import json
import os
from pathlib import Path
import re
import statistics
import struct
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / "whole-backend"))
from check import unicode_source, require, control

DEV = HERE.parent / "resident-mir/rust/build/host/stage1/bin/rustc"
CROX = ROOT / "runs/measureme/target/release/crox"
ENV = {k: v for k, v in os.environ.items() if not k.startswith("RUSTC_GPU_")}
FORBIDDEN = {"required_analysis", "check_type_wf", "typeck_root", "region_scope_tree",
             "thir_body", "mir_built", "mir_promoted", "mir_borrowck", "optimized_mir",
             "mir_drops_elaborated_and_const_checked", "collect_and_partition_mono_items"}


def invoke(folder, mode, args, *, fail=None, **extra):
    at = time.monotonic_ns()
    proc = subprocess.run(args, capture_output=True, timeout=120, env={**ENV, **extra})
    wall_us = (time.monotonic_ns() - at) // 1000
    (folder / f"{mode}.out").write_bytes(proc.stdout)
    (folder / f"{mode}.err").write_bytes(proc.stderr)
    (folder / f"{mode}.json").write_text(json.dumps(dict(command=list(map(str, args)),
        extra={k: str(v) for k, v in extra.items()}, wall_us=wall_us, code=proc.returncode)))
    message = proc.stderr.decode(errors="replace")
    if fail:
        require(proc.returncode and fail in message, f"expected {fail}: {message[-2000:]}")
    else:
        require(proc.returncode == 0, f"{mode}: {message[-2000:]}")
    return message, wall_us


def decode(path):
    data = path.read_bytes()
    magic, *counts, length, files = struct.unpack_from("<4s8I", data)
    require(magic == b"QIN1", "unexpected input version")
    pos = 36
    tables = []
    for count, width in zip([*counts, files], [5, 5, 16, 7, 3, 3, 4], strict=True):
        end = pos + 4 * width * count
        tables.append(list(struct.iter_unpack(f"<{width}I", data[pos:end])))
        pos = end
    require(pos + length == len(data), "wrong input size")
    return (*tables, lambda i: data[pos+i:data.index(b"\x00", pos+i)].decode())


def normalized(tree):
    # The upstream and incremental sysroots have different metadata. Retain
    # dependency resolution paths and every local index; drop build identities.
    tree = re.sub(r"(DefId\(\d+:\d+ ~ \w+)\[[\da-f]+\]", r"\1", tree)
    tree = re.sub(r"DefId\(([1-9]\d*):\d+ ~ ", r"DefId(\1:* ~ ", tree)
    return re.sub(r"Fingerprint\(\s*\d+,\s*\d+,\s*\)", "Fingerprint()", tree)


def check_fields(stock, nodes, text, files, args):
    # Read the stock pretty-printer's nesting, not the fork's diagnostic.
    # BytePos is relative to the complete SourceMap. Translate character
    # columns back to bytes separately for each local source file.
    sources = {}
    for start, end, path, _ in files:
        source = text(path)
        if not Path(source).is_file():
            continue
        data = Path(source).read_text(encoding="utf-8-sig")
        require(end - start == len(data.encode()), f"wrong source extent {source}")
        lines = data.split("\n")
        offsets = [start]
        for line in lines:
            offsets.append(offsets[-1] + len(line.encode()) + 1)
        sources[source] = (lines, offsets)
    index = {n[:2]: i for i, n in enumerate(nodes)}
    parents = {}
    ids = {}
    checked = set()
    arguments = []
    lifetime_syntax = {}
    lifetime_tag = {"syntax: Implicit,": 5, "syntax: ExplicitAnonymous,": 1, "syntax: ExplicitBound,": 1}
    arg_tag = {"Lifetime(": 1, "Type(": 2, "Const(": 3, "Infer(": 4}
    for line in stock.splitlines():
        stripped = line.lstrip()
        depth = (len(line) - len(stripped)) // 4
        parents[depth] = stripped
        ids.pop(depth + 1, None)
        if stripped.startswith("hir_id: HirId("):
            match = re.match(r"hir_id: HirId\(DefId\(0:(\d+) ~ .*\)\.(\d+)\)", stripped)
            require(match, stripped)
            idx = index[tuple(map(int, match.groups()))]
            ids[depth] = idx
            if (parents.get(depth - 4) == "GenericArgs {" and
                    parents.get(depth - 3) == "args: [" and parents.get(depth - 2) in arg_tag):
                require(parents.get(depth - 6) == "PathSegment {", stripped)
                arguments.append((ids[depth - 5], idx, arg_tag[parents[depth - 2]]))
        if stripped in lifetime_tag and parents.get(depth - 1) == "Lifetime {":
            lifetime_syntax[ids[depth]] = lifetime_tag[stripped]
        if not stripped.startswith("span: ") or depth not in ids:
            continue
        match = re.match(r"span: (.+):(\d+):(\d+): (\d+):(\d+) \(#(\d+)\)", stripped)
        if not match or match[1] not in sources:
            continue
        idx = ids[depth]
        node = nodes[idx]
        if parents.get(depth - 1) != text(node[6]) + " {":
            continue
        lines, offsets = sources[match[1]]
        def position(row, column):
            return offsets[int(row)-1] + len(lines[int(row)-1][:int(column)-1].encode())
        expected = position(match[2], match[3]), position(match[4], match[5]), int(match[6])
        require(node[3:6] == expected, f"wrong span {idx}: {expected} != {node[3:6]}")
        checked.add(idx)
    require(checked, "no local spans checked")
    expected = collections.Counter((a, b, lifetime_syntax[b] if t == 1 else t) for a, b, t in arguments)
    observed = collections.Counter(args)
    require(expected == observed, f"path arguments differ: missing {expected - observed}, extra {observed - expected}")
    return len(checked)


def metadata_identity(folder, rmeta):
    """Decode the development dependency independently of the QIN1 producer."""
    invoke(folder, "dependency", [DEV, "-Zls=root", rmeta])
    root = (folder / "dependency.out").read_text()
    match = re.search(r"^name unicode_xid\nhash ([0-9a-f]{32}) stable_crate_id StableCrateId\((\d+)\)$", root, re.M)
    require(match, f"unexpected unicode_xid metadata in {rmeta}")
    return int(match[2]), int(match[1], 16)


def inventory(folder, dependency, *, image=None):
    stock = normalized((folder / "stock.out").read_text())
    actual = normalized((folder / "diagnostic.tree").read_text())
    (folder / "stock.norm").write_text(stock)
    (folder / "diagnostic.norm").write_text(actual)
    require(stock == actual, f"resolved HIR differs, diff {folder}/*.norm")
    crates, owners, nodes, bodies, args, traits, files, text = decode(image or folder / "diagnostic.qin")
    if dependency is not None:
        rows = [row for row in crates if text(row[3]) == "unicode_xid"]
        require(len(rows) == 1, "expected exactly one unicode_xid dependency")
        _, low, high, _, digest = rows[0]
        require((low | high << 32) == dependency[0], "unicode_xid stable ID differs")
        fingerprint = re.fullmatch(r"Svh \{ hash: Fingerprint\((\d+), (\d+)\) \}", text(digest))
        require(fingerprint, f"invalid unicode_xid fingerprint {text(digest)}")
        low, high = map(int, fingerprint.groups())
        require((low | high << 64) == dependency[1], "unicode_xid crate hash differs")
    by_owner = {o: (first, count) for o, _, first, count, _ in owners}
    sections = re.findall(r"^DefId\(0:(\d+) ~ .*?\) => OwnerNodes \{\n(.*?)^\}", stock, re.M | re.S)
    require(len(sections) == len(by_owner) == len(owners), "stock owner count")
    roots = set()
    for owner, section in sections:
        owner = int(owner)
        first, count = by_owner[owner]
        parents = re.findall(r"^        \((\d+), (\d+)\),$", section, re.M)
        require(len(parents) == count, f"node count owner {owner}")
        for local, parent in parents:
            node = nodes[first + int(local)]
            require(node[:2] == (owner, int(local)), f"node address {owner}/{local}")
            if int(local):
                require(node[2] == first + int(parent), f"parent {owner}/{local}")
        roots.update((owner, int(local)) for local in re.findall(r"^        (\d+): Body \{", section, re.M))
    require(len(roots) == len(bodies) and roots == {nodes[b[4]][:2] for b in bodies}, "stock body roots")
    declared = {int(d) for d in re.findall(r"GenericParam \{\s*hir_id: [^\n]+\s*def_id: DefId\(0:(\d+) ", stock)}
    params = {n[9] for n in nodes if text(n[6]) == "GenericParam"}
    require(declared == params, f"generic parameters {declared ^ params}")
    paths = {p: int(d) for d, p in re.findall(r"^DefId\(0:(\d+) ~ (.+?)\) => OwnerNodes", stock, re.M)}
    nested = re.findall(r"def_id: DefId\(0:(\d+) ~ (.+?::\{(closure|constant)#\d+\})\)", stock)
    paths.update({p: int(d) for d, p, _ in nested})
    for label, kind in [("closure", "Closure"), ("constant", "AnonConst")]:
        expected = {int(d): paths[p.rsplit("::", 1)[0]] for d, p, k in nested if k == label}
        require(expected == {b[0]: b[1] for b in bodies if text(b[6]) == kind}, f"{kind} parent differs")
    require(all(nodes[a][0] == nodes[b][0] and text(nodes[a][6]) == "PathSegment"
                for a, b, _ in args), "argument edge")
    spans = check_fields(stock, nodes, text, files, args)
    return dict(local_spans_checked=spans, crates=len(crates), owners=len(owners), nodes=len(nodes), roots=len(roots),
                body_kinds=dict(collections.Counter(text(b[6]) for b in bodies)), generics=len(params),
                arguments=len(args), explicit_arguments=sum(t != 5 for _, _, t in args),
                elided_parameters=sum(text(n[7]) == "Elided" for n in nodes), trait_candidates=len(traits),
                tree_sha256=hashlib.sha256(stock.encode()).hexdigest())


def check_mutations(folder, dependency):
    """Repeat E-062eaf52 one word at a time against the same stock tree."""
    source = folder / "diagnostic.qin"
    crates, owners, nodes, bodies, args, _, _, text = decode(source)
    body = 9 + 5 * (len(crates) + len(owners)) + 16 * len(nodes)
    checks = {}

    def reject(name, word, replacement, reason):
        data = bytearray(source.read_bytes())
        original, = struct.unpack_from("<I", data, 4 * word)
        require(original != replacement, f"ineffective mutation {name}")
        struct.pack_into("<I", data, 4 * word, replacement)
        path = folder / f"{name}.qin"
        path.write_bytes(data)
        try:
            inventory(folder, dependency, image=path)
        except RuntimeError as err:
            if not str(err).startswith(reason):
                raise
            checks[name] = dict(word=word, original=original, replacement=replacement, reason=str(err))
        else:
            raise RuntimeError(f"accepted corrupted {name}")

    if folder.name == "generic":
        i = next(i for i, row in enumerate(bodies) if text(row[6]) == "AnonConst")
        reject("anon-parent", body + 7 * i + 1, 0, "AnonConst parent differs")
    else:
        i = next(i for i, row in enumerate(args) if row[2] == 5)
        reject("implicit", body + 7 * len(bodies) + 3 * i + 2, 1, "path arguments differ")
        i = next(i for i, row in enumerate(crates) if text(row[3]) == "unicode_xid")
        reject("dep-id", 9 + 5 * i + 1, crates[i][1] ^ 1, "unicode_xid stable ID differs")
        std_hash = next(row[4] for row in crates if text(row[3]) == "std")
        reject("dep-hash", 9 + 5 * i + 4, std_hash, "unicode_xid crate hash differs")
    return checks


def experiment(root, name, source, deps=(None, None)):
    folder = root / name
    folder.mkdir()
    flags = ["--crate-type=lib", "--edition=2018", "--crate-name", name, "-O",
             "--emit=metadata", "--cap-lints=allow", source]
    output = folder / "forbidden.rmeta"
    stock, dev = ([rustc, *flags, *(["--extern", f"unicode_xid={dep}"] if dep else [])]
                  for rustc, dep in zip([control.RUSTC, DEV], deps, strict=True))
    invoke(folder, "stock", [*stock, "-Zunpretty=hir-tree"])
    invoke(folder, "positive", [*stock, "-o", folder / "stock.rmeta"])
    cmd = [*dev, "-o", output]
    invoke(folder, "diagnostic", [*cmd, f"-Zself-profile={folder}",
        "-Zself-profile-events=query-provider,query-keys"],
        RUSTC_GPU_QUERY_INPUT=folder / "diagnostic.qin", RUSTC_GPU_QUERY_ORACLE=folder / "diagnostic.tree")
    subprocess.run([CROX, "--minimum-duration", "0", "--dir", folder], cwd=folder, check=True)
    trace = json.loads((folder / "chrome_profiler.json").read_text())
    queries = collections.Counter(q["name"] for q in trace if q["cat"] == "Query")
    require(queries["hir_crate_items"] and not queries.keys() & FORBIDDEN, f"unexpected trace {queries}")
    dependency = metadata_identity(folder, deps[1]) if deps[1] else None
    stats = inventory(folder, dependency)
    stats["rejections"] = check_mutations(folder, dependency)
    earlier = [q["args"]["arg0"] for q in trace if q["name"] == "generics_of"]
    require(all(key.startswith(("std::", "core::", "alloc::", "unicode_xid::")) for key in earlier),
            f"unexpected generic query during expansion: {earlier}")
    stats["dependency_generics"] = earlier
    for fault, error in [("host", "forbidden host query typeck_root"),
                         ("crate", "stale crate identity"), ("missing", "missing or mismatched body root")]:
        target = folder / f"{fault}.qin"
        invoke(folder, fault, cmd, fail=error, RUSTC_GPU_QUERY_INPUT=target, RUSTC_GPU_QUERY_FAULT=fault)
        require(not target.exists() and not output.exists(), f"output on {fault}")
    wall, prep = [], []
    for i in range(5):
        path = folder / f"{i}.qin"
        message, us = invoke(folder, i, cmd, RUSTC_GPU_QUERY_INPUT=path)
        require(path.read_bytes() == (folder / "diagnostic.qin").read_bytes(), "unstable input")
        wall.append(us)
        prep.append(int(re.search(r"prepare_us=(\d+)", message)[1]))
    require(not output.exists(), "unexpected metadata")
    crates, *_ = decode(path)
    _, lo, hi, *_ = crates[0]
    upload = [root / "upload", path, str(lo), str(hi), str(stats["roots"])]
    invoke(folder, "transfer", upload)
    invoke(folder, "foreign", [*upload[:2], str(lo ^ 1), *upload[3:]], fail="device validation failed: 1")
    transfer = json.loads((folder / "transfer.out").read_text())
    require(transfer["bytes"] == path.stat().st_size, "upload length")
    stats.update(wall_us=wall, prepare_us=prep, median_prepare_us=statistics.median(prep),
                 transfer=transfer, queries=dict(queries), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    (folder / "result.json").write_text(json.dumps(stats, indent=2))
    print(name, stats, flush=True)


def main():
    root = Path(tempfile.mkdtemp(prefix="query-input-", dir=ROOT / "runs"))
    print(root, flush=True)
    invoke(root, "build", ["/usr/local/cuda/bin/nvcc", "-ccbin", "/usr/bin/g++", "-arch=sm_121",
        "-O3", "-std=c++17", HERE / "upload.cu", "-o", root / "upload"],
        PATH="/usr/local/cuda/bin:/usr/bin:/bin")
    experiment(root, "generic", HERE / "generic.rs")
    deps = []
    for tag, rustc in [("stock", control.RUSTC), ("dev", DEV)]:
        out = root / f"libunicode_xid_{tag}.rmeta"
        invoke(root, tag, [rustc, "--edition=2015", "--crate-type=lib", "--crate-name=unicode_xid",
            "--emit=metadata", "-O", "--cfg", 'feature="default"', "-o", out,
            unicode_source("unicode-xid", "0.2.6")])
        deps.append(out)
    experiment(root, "rustc_lexer", unicode_source("rustc_lexer", "0.1.0"), deps)


if __name__ == "__main__":
    main()
