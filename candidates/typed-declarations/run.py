"""TASK-088. Compare a single typed image with two earlier cuts and pinned stock rustc."""
from collections import Counter
import importlib.util
import json
from pathlib import Path
import random
import re
from statistics import median
import subprocess
import sys
import tempfile

from image import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "borrowed-aggregates"))
from inputs import invoke, write, source, STOCK, FORK, require, control, sha
sys.path.insert(0, str(HERE.parent / "resolved-declarations"))
import oracle as hir


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE.parent / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


resolved = load("resolved", "resolved-declarations/run.py")
thir = load("thir", "resident-analysis/oracle.py")
query = hir.inventory
MODES = {"QIN5": "JOINT", "QIN3": "TYPED", "QIN4": "DECLS"}


def same_inputs(joint, decls, typed):
    # Declaration and syntax tables precede typeck and use identical offsets.
    # File names and hashes are appended after interning the type strings.
    for key in ("owners", "crates", "nodes", "args", "traits", "bodies", "operands",
                "edges", "imports", "decls", "candidates"):
        require(getattr(joint, key) == getattr(decls, key), f"QIN4 {key} mismatch")
    boundary = min(r[2] for r in decls.files)
    require(joint.pool[:boundary] == decls.pool[:boundary], "declaration text")

    def rows(image, table, offsets):
        return [tuple(image.text(x) if i in offsets else x for i, x in enumerate(row))
                for row in getattr(image, table)]

    for other in (decls, typed):
        for key, offsets in [("files", (2, 3)), ("crates", (3, 4))]:
            require(rows(joint, key, offsets) == rows(other, key, offsets), key)
    offsets = (0, 1, 3, 6, 7)
    for i, (new, old) in enumerate(zip(rows(joint, "typed", offsets), rows(typed, "typed", offsets),
                                         strict=True)):
        require(new == old, f"QIN3 mismatch {i} {new} {old}")
    return resolved.compare(decls, typed)


def stock_check(image, raw, *, expected_scopes=2159):
    scopes = {(int(m[2]), int(m[3])): m[1] for m in thir.SCOPE.finditer(raw)}
    require(len(scopes) == expected_scopes, len(scopes))
    for node, fact in zip(image.nodes, image.typed, strict=True):
        if node[:2] in scopes:
            expected = scopes.pop(node[:2])
            require(query.normalized(expected) == query.normalized(image.text(fact[1])),
                    (node[:2], expected, image.text(fact[1])))
    require(not scopes, list(scopes)[:4])

    # The frozen 2018 closures capture whole locals. Check each separately
    # against the actual THIR upvar expressions, including a zero-slot closure.
    closures, captures = set(), {}
    for c in re.finditer(r"closure_id: DefId\(0:(\d+) .*?\n +args: .*?\n +upvars: (.*?)\n +movability:", raw, re.S):
        owner = int(c[1])
        closures.add(owner)
        entries = re.split(r"^ +id: LocalVarId\(HirId\(DefId\(0:(\d+) ~ .*?\)\.(\d+)\)\)", c[2], flags=re.M)
        for k in range(0, len(entries) - 1, 3):
            part, parent, local = entries[k:k+3]
            ty = re.search(r"^ +ty: (.+)$", part, re.M)[1]
            borrow = re.findall(r"^ +borrow_kind: (.+)$", part, re.M)
            # rustc_mir_build maps a unique immutable loan to ClosureCapture.
            mode = {(): 4, ("Shared",): 1, ("Mut { kind: ClosureCapture }",): 2,
                    ("Mut { kind: Default }",): 3}[tuple(borrow)]
            captures[owner, k // 3] = ((int(parent), int(local)), mode, ty)
    expected = {n[9] for n in image.nodes if image.text(n[7]) == "Closure"}
    require(closures == expected and len(closures) == 7 and len(captures) == 8, closures)
    for owner, slot, site, mode, _, _, _, _, count, *_ in image.captures:
        base, use, ty = captures.pop((owner, slot))
        source_ty = image.text(image.typed[site][0])
        prefix = {1: "&'{erased} ", 2: "&'{erased} mut ", 3: "&'{erased} mut ", 4: ""}[use]
        require((base, use, ty, 0) == (image.nodes[site][:2], mode, prefix + source_ty, count),
                (owner, slot, base, use, ty, source_ty))
    require(not captures, captures)
    return dict(scopes=expected_scopes, closures=sorted(closures), captures=len(image.captures))


def providers(folder):
    subprocess.run([query.CROX, "--minimum-duration", "0", "--dir", folder], cwd=folder, check=True)
    trace = json.loads((folder / "chrome_profiler.json").read_text())
    queries = Counter(q["name"] for q in trace if q["cat"] == "Query")
    denied = (query.FORBIDDEN - {"check_type_wf", "typeck_root", "region_scope_tree"}) | {
        "needs_drop_raw", "dropck_outlives", "mir_for_ctfe", "mir_const_qualif", "adt_drop_tys"}
    require(queries["typeck_root"] == 67 and not queries.keys() & denied, queries)
    return queries


def project(folder, fork, flags, tag, mode="QIN5", *, fault=None, trace=False, extra=None):
    out = folder / (tag + ".qin")
    forbidden = folder / "unexpected.rmeta"
    env = {**(extra or {}), "RUSTC_GPU_QUERY_" + MODES[mode]: "1", "RUSTC_GPU_SOURCE_ABI": control.PIN[:9],
           "RUSTC_GPU_QUERY_INPUT": str(out)}
    cmd = [fork, *flags, "--sysroot", control.SYSROOT, "--emit=metadata", "-o", forbidden]
    if folder.name == "lexer":
        env["RUSTC_GPU_QUERY_IMPORT"] = "unicode_xid"
    if trace:
        env["RUSTC_GPU_QUERY_ORACLE"] = str(folder / "diagnostic.tree")
        cmd.extend([f"-Zself-profile={folder}", "-Zself-profile-events=query-provider,query-keys"])
    if fault:
        env["RUSTC_GPU_QUERY_FAULT"] = tag
    us, log = invoke(folder, tag, cmd, extra=env, code=1 if fault else 0)
    require(not forbidden.exists() and out.exists() == (fault is None), (tag, log))
    if fault:
        require(fault in log, log)
        return
    return dict(process_us=us, prepare_us=int(re.search(r"prepare_us=(\d+)", log)[1]))


def field_projection(root, fork):
    src = root / "probe.rs"
    src.write_text("pub struct Pair { a:u32,b:u32 }\n"
                   "pub fn check(p:Pair)->u32 { let f=|| p.b; f() + p.a }\n")
    flags = [src, "--edition=2021", "--crate-type=lib"]
    invoke(root, "probe-stock", [STOCK, *flags, "-Zunpretty=thir-tree"])
    project(root, fork, flags, "probe")
    image = Image(root / "probe.qin")
    upvars = (root / "probe-stock.out").read_text().split("upvars: [")[1].split("movability:")[0]
    variant, field = re.findall(r"variant_index: (\d+)\s+name: (\d+)", upvars)[0]
    capture, = image.captures
    projection, = image.projections
    require("borrow_kind: Shared" in upvars and "ty: &'{erased} u32" in upvars
            and capture[3] == 1 and projection[:3] == (2, int(field), int(variant)) == (2, 1, 0)
            and image.type_row(projection[3])[:2] == (4, 3), (capture, projection))
    return dict(capture=capture, projection=projection)


def experiment(root, fork):
    print(root, flush=True)
    folder = root / "lexer"
    folder.mkdir()
    flags = source(folder)
    for stage in ("hir", "thir"):
        invoke(folder, "stock-" + stage, [STOCK, *flags, "-Zunpretty=" + stage + "-tree"])
    project(folder, fork, flags, "diagnostic", trace=True)
    joint = Image(folder / "diagnostic.qin")
    inventory = hir.check((folder / "stock-hir.out").read_text(), joint,
                          (folder / "diagnostic.tree").read_text())
    require([inventory[k] for k in ("owners", "bodies", "roots", "Expr", "methods", "operand_edges")]
            == [124, 74, 67, 2190, 234, 4746], inventory)
    counts = {k: len(getattr(joint, k)) for k in ("types", "sites", "adjustments", "parameters",
              "bindings", "patterns", "captures", "projections", "fields")}
    report = dict(lexer=sha(flags[0].read_bytes()), inventory=inventory, structure=counts,
                  stock=stock_check(joint, (folder / "stock-thir.out").read_text()),
                  providers=providers(folder), projection=field_projection(root, fork),
                  dependency=resolved.verify_identity(root, STOCK, folder / "libunicode_xid.rmeta", joint))
    print(report["stock"], counts, flush=True)
    report["faults"] = {"capture": "QIN5 mismatched capture", "thir": "forbidden host query thir_body",
                        "mir": "forbidden host query mir_built", "loan": "forbidden host query mir_borrowck"}
    for tag, fault in report["faults"].items():
        project(folder, fork, flags, tag, fault=fault)

    rng = random.Random(88)
    policies = report["policies"] = {mode: dict(samples=[]) for mode in MODES}
    report["schedule"] = [rng.sample(list(MODES), len(MODES)) for _ in range(6)]
    for i, order in enumerate(report["schedule"]):
        for mode in order:
            tag = f"{mode}-{i}" if i else mode
            row = policies[mode]
            row["samples"].append(project(folder, fork, flags, tag, mode))
            path = folder / (tag + ".qin")
            digest = sha(path.read_bytes())
            if i:
                require(digest == row["sha256"], f"nondeterministic {tag}")
                path.unlink()
            else:
                require(Image(path).magic.decode() == mode, path)
                row.update(sha256=digest, bytes=path.stat().st_size)
    require(sha((folder / "diagnostic.qin").read_bytes()) == policies["QIN5"]["sha256"], "trace changed output")
    report["paired"] = same_inputs(joint, Image(folder / "QIN4.qin"), Image(folder / "QIN3.qin"))
    policies["paired"] = dict(bytes=policies["QIN3"]["bytes"] + policies["QIN4"]["bytes"],
        samples=[{k: a[k] + b[k] for k in a}
                 for a, b in zip(policies["QIN3"]["samples"], policies["QIN4"]["samples"], strict=True)])
    for mode, row in policies.items():
        for key in ("process_us", "prepare_us"):
            row[key] = median(sample[key] for sample in row["samples"][1:])
        print(mode, row["bytes"], row["process_us"], row["prepare_us"])
    write(root / "results.json", report)


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="typed-declarations-", dir=control.ROOT / "runs"))
    write(root / "identity.json", info)
    experiment(root, FORK)


if __name__ == "__main__":
    main()
