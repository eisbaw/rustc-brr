"""Offline stock HIR tree and THIR method checks for slice/iterator operations."""

import re
from types import SimpleNamespace


def check_ir(raw, folder, product, b):
    """Check links in the private IR against decoded source and declarations."""
    require = raw.require
    nodes = b["graph"]
    ir = b["ir"]
    source = raw.inputs(folder / "src")
    base = sum(map(len, source[: raw.FILES.index(b["file"])]))
    text = b"".join(source)
    cursor = source[raw.FILES.index("cursor.rs")]
    offset = sum(map(len, source[: raw.FILES.index("cursor.rs")]))
    fields = {
        offset + m.start(1): (m[1], 8 if m[2] == b"usize" else 20)
        for m in re.finditer(rb"^    (\w+): (usize|Chars)\b", cursor, re.M)
    }

    def word(at):
        match = re.match(rb"\w+", text[at:])
        require(match, at)
        return match[0]

    def ty(i):
        return nodes[i]["type"]

    def kids(i):
        return nodes[i]["children"]

    terms = [t[0] for t in b["contract"]["terms"]]
    result = terms[-1]
    if result == 19:
        result = {13: 26, 20: 20}[terms[-2]]
    elif terms[-2] == 21:
        result = {3: 27, 8: 28}[result]
    require(
        b["input"] == {12: 12, 13: 26}[terms[1]]
        and b["result"] == ty(b["root"]) == result,
        b["path"],
    )
    require(
        tuple(ir[0]) == (48, 0, 0, 0, 0, 1)
        and tuple(ir[-1]) == (69, 0, b["root"], 0, 0, len(ir)),
        b["path"],
    )
    # Types are private descriptor kinds. Each block result, cursor field and
    # option payload must be supplied by a compatible expression in this tree.
    for i, node in enumerate(nodes[1:], 1):
        if node["kind"] in ("Field", "FieldExpr"):
            label, kind = fields[node["binding"]]
            require(word(base + node["token"]) == label and ty(i) == kind, node)
        if node["kind"] == "Path" and node["binding"]:
            require(word(base + node["token"]) == word(node["binding"]), node)
    unary = {55: (12, 8), 56: (12, 2), 59: (20, 27), 64: (27, 3), 66: (2, 2)}
    binary = {58: (12, 3, 28), 60: (20, 8, 27), 65: (8, 8, 8)}
    for pc, (op, d, a, v, target, nxt) in enumerate(ir):
        require(nxt == pc + 1 and (48 <= op <= 70 or op == 15), (pc, op))
        if op in (67, 68, 70):
            require(pc + 1 < target < len(ir), (pc, target))
        if op in unary:
            require(kids(d) == [a] and (ty(a), ty(d)) == unary[op], ir[pc])
        elif op in binary:
            require(kids(d) == [a, v] and (ty(a), ty(v), ty(d)) == binary[op], ir[pc])
        elif op == 15:
            require(
                1 <= target <= len(product["owners"])
                and kids(d) == [a]
                and ty(a) == 26
                and ty(d) == 20,
                ir[pc],
            )
            callee = product["owners"][target - 1]
            decl = re.search(rb"\bfn\s+(\w+)", cursor[callee["start"] : callee["end"]])
            require(
                decl
                and nodes[d]["binding"] == offset + callee["start"] + decl.start(1),
                nodes[d],
            )
        elif op in (49, 50):
            index = op - 49
            require(
                nodes[d]["binding"] == b["contract"]["bindings"][index]
                and ty(d) == (8 if index else b["input"]),
                ir[pc],
            )
        elif op == 52:
            require(
                kids(d) == [a] and ty(a) == 26 and {8: 2, 20: 0}[ty(d)] == v, ir[pc]
            )
        elif op == 53:
            require(
                {kids(k)[0] for k in kids(d)} == {a, v}
                and (ty(a), ty(v), ty(d)) == (20, 8, 26),
                ir[pc],
            )
        elif op == 54:
            if nodes[d]["kind"] == "Path":
                require(
                    any(
                        n["kind"] == "Pattern"
                        and n["binding"] == nodes[d]["binding"]
                        and n["value"] == a
                        for n in nodes[1:]
                    ),
                    ir[pc],
                )
            else:
                require(kids(d)[-1] == a, ir[pc])
            require(ty(d) == ty(a) or (ty(d), ty(a)) in ((12, 20), (20, 12)), ir[pc])
        elif op == 57:
            arg, lit = kids(d)
            require(
                arg == a
                and ty(a) == 12
                and ty(d) == 2
                and ty(lit) == 29
                and 1 <= target <= 4,
                ir[pc],
            )
            start = base + nodes[lit]["token"]
            require(
                text[start : start + target + 2]
                == b'"' + v.to_bytes(4, "little")[:target] + b'"',
                ir[pc],
            )
        elif op == 61:
            require(
                kids(d) == [a, v] and ty(d) == ty(v) == {27: 3, 28: 8}[ty(a)], ir[pc]
            )
        elif op == 63:
            require(
                kids(d)[1] == a
                and ty(kids(d)[0]) == 30
                and ty(a) == {27: 3, 28: 8}[ty(d)],
                ir[pc],
            )
        elif op == 69:
            require(ty(a) == result, ir[pc])


def compare(raw, verify, folder, product, oracle, thir):
    require = raw.require
    sections = {
        int(t.split(":")[1].split()[0]): t
        for t in re.split(
            r"(?=^DefId\()", (folder / "oracle-hir.out").read_text(), flags=re.M
        )
        if t.startswith("DefId(")
    }
    cache = {}
    verified = {}
    for b in product["owners"]:
        if not b["view"]:
            continue
        path = b["path"]
        row = oracle[path]
        require(not b["reason"] and "contract" in b, path)

        check_ir(raw, folder, product, b)

        def location(span, directory, files):
            if span == "no-location (#0)" or span.startswith(
                "library/core/src/macros/"
            ):
                return row["file"], -1, -1, 0, 0
            return raw.oracle.location(span, directory, files)

        reader = SimpleNamespace(
            oracle=SimpleNamespace(location=location), require=require
        )
        root = verify.stock_graph(reader, sections, row, folder, cache)
        synthetic = []

        def normalize(x):
            kind, lo, hi, kids = (x[k] for k in ("kind", "lo", "hi", "children"))
            if lo == -1:
                # The stock release expansion wraps the condition in cfg! and
                # assert!. Only collapse this shape with exactly one source root.
                def shape(n):
                    if n["lo"] != -1:
                        synthetic.append(n)
                        return "source"
                    return (n["kind"], *map(shape, n["children"]))

                require(
                    shape(x)
                    == (
                        "If",
                        ("Lit",),
                        (
                            "Block",
                            (
                                "If",
                                ("Unary", "source"),
                                ("Block", ("Call", ("Path",), ("Lit",))),
                            ),
                        ),
                    )
                    and len(synthetic) == 1,
                    path,
                )
                return ("Macro", [normalize(synthetic[0])])
            if kind == "Match":
                # A question mark lowers to Try::branch + FromResidual.
                require(
                    [n["kind"] for n in kids] == ["Call", "Ret", "Path"]
                    and [n["kind"] for n in kids[0]["children"]]
                    == ["Path", "MethodCall"]
                    and len(kids[1]["children"]) == 1
                    and kids[1]["children"][0]["kind"] == "Call",
                    path,
                )
                kind, kids = "Try", kids[0]["children"][1:]
            return (kind, lo, hi, [normalize(k) for k in kids])

        def observed(x):
            k, lo, hi, children = x
            if k == "Macro":
                return k, [observed(child) for child in children]
            return k, lo, hi, [observed(child) for child in children]

        actual = observed(verify.observed(b)[0])
        expected = normalize(root)
        require(expected == actual, (path, expected, actual))
        methods = []
        for op, dst, a, _, target, _ in b["ir"]:
            if op == 15:
                callee = product["owners"][target - 1]
                require(callee["view"] and callee["result"] == 20, callee["path"])
                methods.append(callee["path"])
            elif op == 54 and b["graph"][dst]["kind"] == "MethodCall":
                methods.append(
                    {
                        (12, 20): "str::{impl#0}::chars",
                        (20, 12): "str::iter::{impl#4}::as_str",
                        (20, 20): "clone::Clone::clone",
                    }[b["graph"][a]["type"], b["graph"][dst]["type"]]
                )
            elif op in (55, 56, 57, 58):
                methods.append(
                    "str::{impl#0}::"
                    + ["len", "is_empty", "starts_with", "find"][op - 55]
                )
            elif op in (59, 60):
                methods.append(
                    "iter::traits::iterator::Iterator::"
                    + ("next" if op == 59 else "nth")
                )
            elif op == 61:
                methods.append("option::{impl#0}::unwrap_or")
            elif op == 64:
                methods.extend(
                    (
                        "ops::try_trait::Try::branch",
                        "ops::try_trait::FromResidual::from_residual",
                    )
                )
        calls = re.findall(
            r"kind: Call \{\s+ty: FnDef\(\s+DefId\(\d+:\d+ ~ \w+\[\w+\]::([^\n]*)\),",
            thir[row["def_id"]],
        )
        if synthetic:
            require(calls[1] == "panicking::panic", calls)
            calls.pop(1)
        require(calls == methods, (path, calls, methods))
        verified[path] = dict(methods=methods, nodes=b["count"], instructions=b["nir"])
    require(len(verified) == 8, verified)
    return verified
