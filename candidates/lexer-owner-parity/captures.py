"""Join THIR capture operands and uses to source bindings in the device graph."""

import re
from collections import Counter


# Private device types. Shared literals lower to lengths, and the shared
# scalar is copied at the lazy call. These are not rustc loan records.
TYPES = {
    ("value", "&'{erased} str"): 39,
    ("shared", "&'{erased} str"): 58,
    ("shared", "std::str::Chars<'{erased}>"): 59,
    ("shared", "u32"): 5,
    ("mut", "&'{erased} mut F/#0"): 61,
}
LOCAL = r"HirId\(DefId\(0:(\d+) ~ [^\n]+\)\.(\d+)\)"


def expressions(part):
    return re.findall(r"^        Expr \{\n(.*?)^        \},", part, re.S | re.M)


def compare(raw, folder, product, stock, hir, thir):
    require, single = raw.require, raw.oracle.single
    src = folder / "src"
    files = {}
    starts = {}
    offset = 0
    for file in raw.FILES:
        starts[file] = offset
        offset += (src / file).stat().st_size
    bindings = {}
    for owner, local, name, span in re.findall(
        r"kind: Binding\(\s+BindingMode\(\s+No,\s+(?:Mut|Not),\s+\),\s+"
        + LOCAL
        + r",\s+(\w+)#0,\s+None,\s+\),\s+span: (.+),$",
        hir,
        re.M,
    ):
        bindings[owner, local] = name, span
    indexed = {b["path"]: b for b in product["owners"]}
    report = {}
    for row in stock:
        if row["kind"] != "Closure":
            continue
        path, owner, child = row["path"], row["owner"], row["def_id"]
        b = indexed[path]
        parent = product["owners"][b["parent"] - 1]
        require(b["parent"] and parent["path"] == path.rsplit("::", 1)[0], path)
        exprs = expressions(thir[owner])
        (closure,) = [e for e in exprs if f"closure_id: DefId(0:{child} " in e]
        args = single(r"upvars: \[([^]]*)\]", closure)
        captures = {}
        for ref in re.findall(r"e(\d+),", args):
            expr = exprs[int(ref)]
            mode = "value"
            if "kind: Borrow {" in expr:
                kind = single(
                    r"borrow_kind: (Shared|Mut \{\s+kind: ClosureCapture,\s+\}),", expr
                )
                mode = "shared" if kind == "Shared" else "mut"
                expr = exprs[int(single(r"arg: e(\d+),", expr))]
            require("kind: VarRef {" in expr, expr)
            key = single(LOCAL, expr)
            require(int(key[0]) == owner and key not in captures, key)
            name, span = bindings[key]
            file, _, end, ctxt, text = raw.oracle.location(span, src, files)
            require(not ctxt and text.decode() in (name, "mut " + name), text)
            ty = single(r"^            ty: (.+),$", expr)
            captures[key] = dict(
                name=name,
                mode=mode,
                ty=ty,
                binding=starts[file] + end - len(name.encode()),
                device_type=TYPES[mode, ty],
            )
        expected = Counter()
        used = set()
        for expr in expressions(thir[child]):
            if "kind: UpvarRef {" not in expr:
                continue
            key = single(LOCAL, expr)
            cap = captures[key]
            used.add(key)
            file, lo, hi, ctxt, text = raw.oracle.location(
                single(r"^            span: (.+),$", expr), src, files
            )
            require(
                file == b["file"]
                and not ctxt
                and text.decode() == cap["name"]
                and single(r"^            ty: (.+),$", expr) == cap["ty"],
                expr,
            )
            expected[lo, hi, cap["binding"], cap["device_type"]] += 1
        require(used == set(captures) and b["captures"] == len(captures), path)
        targets = {v["binding"] for v in captures.values()}
        observed = Counter(
            (n["lo"], n["hi"], n["binding"], n["type"])
            for n in b["graph"][1:]
            if n["kind"] == "Path" and n["binding"] in targets
        )
        require(expected == observed, (path, expected, observed))
        report[path] = dict(captures=list(captures.values()), uses=expected.total())
    require(
        len(report) == 7 and sum(len(r["captures"]) for r in report.values()) == 8,
        report,
    )
    return report
