"""TASK-081. Fresh, independent resolved HIR and development controls on GX10."""
import collections
import hashlib
import json
from pathlib import Path
import random
import re
from statistics import median
import subprocess
import tempfile

import oracle
from image import Image

HERE = Path(__file__).resolve().parent
query = oracle.inventory
invoke, control, require = query.invoke, query.control, query.require
STOCK, FORK = control.RUSTC, control.CANDIDATE_RUSTC
MODES = {"QIN4": "DECLS", "QIN2": "SYNTAX", "QIN3": "TYPED"}
MAX = (1 << 32) - 1


def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, default=str) + "\n")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dependency(root, tag, compiler, source):
    path = root / f"libunicode_xid_{tag}.rmeta"
    invoke(root, f"xid-{tag}", [compiler, "--crate-name=unicode_xid", "--crate-type=lib",
           "--edition=2015", "--emit=metadata", "--cfg", 'feature="default"', "-O", source, "-o", path])
    return path


def verify_identity(root, fork, dep, image):
    invoke(root, "dependency", [fork, "-Zls=root", dep])
    match = re.search(r"^name unicode_xid\nhash ([0-9a-f]{32}) stable_crate_id StableCrateId\((\d+)\)$",
                      (root / "dependency.out").read_text(), re.M)
    require(match, "unexpected unicode_xid metadata")
    row, = [r for r in image.crates if image.text(r[3]) == "unicode_xid"]
    crate, lo, hi, _, digest = row
    fingerprint = re.fullmatch(r"Svh \{ hash: Fingerprint\((\d+), (\d+)\) \}", image.text(digest))
    require(fingerprint and (int(fingerprint[1]) | int(fingerprint[2]) << 64) == int(match[1], 16)
            and (lo | hi << 32) == int(match[2]), "dependency fingerprint differs")
    methods = [image.text(r[6]) for r in image.imports if r[4] == crate]
    require(len(methods) == 2 and len(set(methods)) == 2, "unicode_xid import declarations")
    return dict(sha256=sha(dep), svh=match[1], stable_id=match[2], symbols=methods)


def compare(image, typed):
    require(image.magic == b"QIN4" and typed.magic == b"QIN3" and not image.typed, "input policies")
    local = {(0, d[0]): image.text(n[8]) for n, d in zip(image.nodes, image.decls, strict=True)
             if image.text(n[6]) == "ImplItem"}
    external = {c[:2]: (image.text(c[4]), image.text(c[5])) for c in image.candidates}
    require(len(external) == len(image.candidates), "duplicate candidate declaration")
    calls = collections.Counter()
    paths = collections.defaultdict(set)
    for i, (n, ref) in enumerate(zip(image.nodes, typed.nodes, strict=True)):
        require(n[:2] == ref[:2] and image.text(n[7]) == typed.text(ref[7]), f"node differs {i}")
        if image.text(n[7]) != "MethodCall":
            continue
        name = image.text(image.nodes[image.children(i)[0]][8])
        target = typed.typed[i]
        key, path = target[4:6], typed.text(target[6])
        if key[0]:
            require(external.get(key) == (name, path), f"missing external candidate {i}: {key} {path}")
            calls["external"] += 1
        else:
            require(local.get(key) == name, f"missing local candidate {i}: {name} {key}")
            calls["local"] += 1
        paths[name].add(path)
    require(calls == {"external": 85, "local": 149} and len(paths["chars"]) == 2, "method inventory")
    sparse = collections.Counter()
    for i, n in enumerate(image.nodes):
        if not any(image.operands[i][1:]):
            sparse[f"{image.text(n[6])}/{image.text(n[7])}"] += 1
    return dict(calls=calls, local_impl_items=len(local), external_declarations=len(external),
                targets={k: sorted(v) for k, v in paths.items()}, empty_operands=sparse)


def check_providers(root):
    subprocess.run([query.CROX, "--minimum-duration", "0", "--dir", root], cwd=root, check=True)
    trace = json.loads((root / "chrome_profiler.json").read_text())
    queries = collections.Counter(q["name"] for q in trace if q["cat"] == "Query")
    require(queries["hir_crate_items"] and not queries.keys() & query.FORBIDDEN,
            f"unexpected host query {queries}")
    details = [(q["name"], q["args"]["arg0"]) for q in trace
               if q["name"] in ("fn_sig", "generics_of", "type_of")]
    require(details and all(k.startswith(("core::", "std::", "alloc::", "unicode_xid::"))
                            for _, k in details), f"host declaration queries: {details[:10]}")
    write(root / "providers.json", dict(queries=queries, external=details))
    return dict(queries=queries, external=len(details))


def visibility(root, fork):
    source, client = root / "probe.rs", root / "client.rs"
    client.write_text("fn main(){ assert!(probe::check(7)); }")
    rows = {}
    for tag, prefix, expected in [("public", "pub       ", MAX), ("restricted", "pub(crate)", 0)]:
        d = root / tag
        d.mkdir()
        source.write_text(prefix + " fn check(x:u64)->bool { x>5u64 }\n")
        (d / "source.rs").write_bytes(source.read_bytes())
        out = d / "libprobe.rlib"
        flags = ["--crate-type=rlib", "--crate-name=probe", "--edition=2021", "-O", source]
        invoke(d, "stock", [STOCK, *flags, "-o", out])
        invoke(d, "client", [STOCK, client, "--edition=2021", "--extern", f"probe={out}",
               "-o", d / "client"], fail="E0603" if expected == 0 else None)
        if expected == MAX:
            invoke(d, "execute", [d / "client"])
        raw = d / "public.qin"
        forbidden = d / "unexpected.rlib"
        invoke(d, "declaration", [fork, *flags, "--sysroot", control.SYSROOT, "-o", forbidden],
               RUSTC_GPU_QUERY_INPUT=raw, RUSTC_GPU_QUERY_DECLS="1", RUSTC_GPU_SOURCE_ABI=control.PIN[:9])
        require(not forbidden.exists(), "unexpected visibility output")
        image = Image(raw)
        i, = [i for i, n in enumerate(image.nodes) if image.text(n[8]) == "check"]
        decl = image.decls[i]
        require(decl[1:3] == (0, expected), f"{tag}: {decl}")
        rows[tag] = dict(span=image.nodes[i][3:5], declaration=decl)
    require(rows["public"]["span"] == rows["restricted"]["span"], "visibility source offsets changed")
    return rows


def transport(root, raw):
    _, us = invoke(root, raw.stem + "-transfer", [root / "upload", raw])
    log = (root / f"{raw.stem}-transfer.out").read_text()
    events = [float(t) for t in re.findall(r"^event_us ([\d.]+)", log, re.M)]
    walls = [float(t) for t in re.findall(r"wall_us ([\d.]+)", log)]
    require(len(events) == len(walls) == 32, "transport samples")
    return dict(setup_us=float(re.search(r"setup_us ([\d.]+)", log)[1]), probe_process_us=us,
                event_us=events, wall_us=walls, warm_us=median(events[1:]), warm_wall_us=median(walls[1:]))


def experiment(root, fork):
    print(root, flush=True)
    invoke(root, "build", ["/usr/local/cuda/bin/nvcc", "-ccbin", "/usr/bin/g++", "-arch=sm_121",
           "-O3", "-std=c++17", HERE / "upload.cu", "-o", root / "upload"],
           PATH="/usr/local/cuda/bin:/usr/bin:/bin")
    xid = query.unicode_source("unicode-xid", "0.2.6")
    stock_dep = dependency(root, "stock", STOCK, xid)
    dep = dependency(root, "fork", fork, xid)
    lexer = query.unicode_source("rustc_lexer", "0.1.0")
    flags = ["--crate-type=lib", "--edition=2018", "--crate-name=rustc_lexer", "-O",
             "--emit=metadata", "--cap-lints=allow", lexer]
    stock = [STOCK, *flags, "--extern", f"unicode_xid={stock_dep}"]
    forbidden = root / "unexpected.rmeta"
    cmd = [fork, *flags, "--extern", f"unicode_xid={dep}", "-o", forbidden]
    invoke(root, "stock", [*stock, "-Zunpretty=hir-tree"])
    invoke(root, "stock-metadata", [*stock, "-o", root / "stock.rmeta"])

    def generate(tag, path, mode="QIN4", *, diagnostic=False, fault=None, fail=None):
        opts = {"RUSTC_GPU_QUERY_INPUT": path, f"RUSTC_GPU_QUERY_{MODES[mode]}": "1",
                "RUSTC_GPU_QUERY_IMPORT": "unicode_xid"}
        extra = []
        if diagnostic:
            opts["RUSTC_GPU_QUERY_ORACLE"] = root / "diagnostic.tree"
            extra = [f"-Zself-profile={root}", "-Zself-profile-events=query-provider,query-keys"]
        if fault:
            opts["RUSTC_GPU_QUERY_FAULT"] = fault
        msg, us = invoke(root, tag, [*cmd, *extra], fail=fail, **opts)
        require(not forbidden.exists() and path.exists() == (fail is None), f"{tag}: publication")
        if not fail:
            return dict(process_us=us, prepare_us=int(re.search(r"prepare_us=(\d+)", msg)[1]))

    diagnostic = root / "diagnostic.qin"
    generate("diagnostic", diagnostic, diagnostic=True)
    image = Image(diagnostic)
    inventory = oracle.check((root / "stock.out").read_text(), image, (root / "diagnostic.tree").read_text())
    require([inventory[k] for k in ("bodies", "roots", "Expr", "methods")] == [74, 67, 2190, 234],
            "pinned lexer inventory drift")
    report = dict(lexer=sha(lexer), source_xid=sha(xid), upload=sha(root / "upload"),
                  inventory=inventory, providers=check_providers(root),
                  dependency=verify_identity(root, fork, dep, image), visibility=visibility(root, fork))
    faults = {"candidate": "QIN4 mismatched candidate", "elision": "QIN4 mismatched lifetime argument",
              "host": "forbidden host query typeck_root"}
    for fault, message in faults.items():
        generate(fault, root / f"{fault}.qin", fault=fault, fail=message)
    report["refusals"] = faults
    rng = random.Random(81)
    schedule = report["schedule"] = []
    data = report["policies"] = {m: {"samples": []} for m in MODES}
    for i in range(6):
        order = rng.sample(list(MODES), len(MODES))
        schedule.append(order)
        for mode in order:
            raw = root / f"{mode}.qin"
            path = root / f"{mode}-{i}.qin" if i else raw
            data[mode]["samples"].append(generate(path.stem, path, mode))
            if i:
                require(sha(raw) == sha(path), f"{mode}: input not deterministic")
                path.unlink()
            else:
                require(Image(path).magic.decode() == mode, "wrong boundary")
    require(sha(root / "QIN4.qin") == sha(diagnostic), "diagnostic differs from timed data")
    report["comparison"] = compare(image, Image(root / "QIN3.qin"))
    for mode, row in data.items():
        raw = root / f"{mode}.qin"
        row.update(sha256=sha(raw), bytes=raw.stat().st_size, upload=transport(root, raw))
        for key in ("process_us", "prepare_us"):
            row[key] = median(sample[key] for sample in row["samples"][1:])
        print(mode, row["bytes"], row["process_us"], row["prepare_us"], row["upload"]["warm_us"], flush=True)
    write(root / "results.json", report)
    print(inventory, flush=True)


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="resolved-declarations-", dir=control.ROOT / "runs"))
    write(root / "identity.json", info)
    experiment(root, FORK)


if __name__ == "__main__":
    main()
