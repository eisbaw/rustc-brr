"""Use the stock decision-tree comparator with the decoded device branches."""

from pathlib import Path
import runpy
from types import SimpleNamespace
import stock
from reader import check

S = runpy.run_path(str(Path(__file__).resolve().parents[1] / "lexer-loans/switches.py"))


def load(folder, q, refs):
    tags = S["constructors"]((folder / "stock-thir.out").read_text())
    variants = stock.variants(folder)
    for r in refs.values():
        dump = (
            folder
            / "dump"
            / (
                "rustc_lexer."
                + r["path"].replace("::", "-")
                + ".ElaborateDrops.after.mir"
            )
        )
        if dump.exists():
            r["blocks"] = stock.read_mir(dump)
            r["tags"] = tags
            r["variants"] = variants


def match_root(q, site):
    while q.text(q.nodes[site][6]) == "Pat":
        site = q.nodes[site][2]
    if q.text(q.nodes[site][6]) == "Arm":
        site = q.nodes[site][2]
    op = q.text(q.nodes[site][7])
    check(op in ("Let", "Match"), ("scrutinee", site))
    return q.children(site)[int(op == "Let")]


class Decisions(S["Decisions"]):
    def pattern_site(self, pc, op, variants):
        root = match_root(self.q, op.site)
        field = tuple(index for kind, index, _ in op.place.projection if kind == 1)
        if op.op == 28:
            key = op.crate, op.target
            value = 0 if key == (2, self.equal) else variants[key]
            self.values[root][field].add(-1)
        else:
            value = op.b
            self.values[root][field].add(0)
        self.pattern[pc] = (root, field, value, value)
        self.values[root][field].update((value, value + 1))


def operation(q, b, pc, x, variants):
    # Adapt op names and fields only. All edges and compared values come
    # directly from the decoded blocks, never from the stock control.
    op = {2: 8, 3: 9, 7: 20, 9: 16, 12: 1, 13: 2, 14: 28, 15: 29, 16: 3, 18: 6}.get(
        x.op, 0
    )
    site = x.site
    n = q.nodes[site]
    children = q.children(site)
    tag = q.text(n[7])
    a = value = extra = target = crate = 0
    for p in x.args:
        role, source, _ = b.locals[p.local]
        use = q.nodes[p.site]
        if q.text(use[7]) == "Path" and use[10] == 2 and role == 3:
            check(source == use[12], ("binding origin", site, p.site))
        if q.text(use[7]) == "Field":
            (base,) = q.children(p.site)
            check(
                source == q.nodes[base][12]
                and p.projection == ((1, dict(q.fields)[p.site], 0),),
                "field place",
            )
        if (
            role in (4, 5)
            and not p.projection
            and q.text(use[6]) == "Expr"
            and x.op in (7, 9, 12)
        ):
            check(source == p.site, ("value origin", site, p.site, source))
    if x.op == 2:
        check(x.imm == q.operands[site][3:5], ("literal", site))
        a = x.imm[0]
        extra = q.operands[site][2]
    if x.op == 4:
        check(
            q.text(n[8]) == 'Str("' + x.imm[0].decode() + '", Cooked)', ("bytes", site)
        )
    if x.op in (6, 7):
        extra = x.imm[0]
        check(
            {**S["PRIMITIVES"], 8: "Not"}.get(extra) == q.text(n[8])
            and [p.site for p in x.args] == children,
            ("operator", site),
        )
    if x.op in (3, 9, 14):
        crate, target, ordinal = x.imm
        if x.op == 14:
            key = children[0] if tag == "Expr" else site
            wanted = q.typed[key][4:6] if q.typed[key][5] else q.nodes[key][11:13]
            check(
                (crate, target) == wanted
                and ordinal == (0 if crate else variants[wanted] + 1),
                ("variant", site),
            )
        if x.op == 3:
            check(
                (crate, target) == n[11:13]
                or (crate, target) == q.type_row(q.sites[site][0])[2:4],
                ("item", site),
            )
        if (crate, target) in variants and not crate:
            check(ordinal == variants[crate, target] + 1, ("ordinal", site))
    if x.op == 13:
        a = x.args[0].site
        check(
            a == children[int(q.text(n[6]) == "Arm")]
            and bool(x.dst) == (tag == "Binary"),
            ("condition", site),
        )
    if x.op == 15:
        check(x.imm == q.operands[children[0]][3:5], ("pattern literal", site))
        value = x.imm[0]
    return SimpleNamespace(
        op=op,
        site=site,
        crate=crate,
        target=target,
        extra=extra,
        a=a,
        b=value,
        next=x.normal,
        other=x.other,
        place=x.args[0] if x.args else None,
    )


def compare(q, b, ref, counts):
    variants = ref["variants"]
    code = {i: operation(q, b, i, x, variants) for i, x in b.code.items()}
    model = Decisions(
        q, code, ref, variants, "ElaborateDrops", ref["blocks"], ref["tags"]
    )
    model.compare(b.entry)
    for row in model.decisions:
        check(
            set(row["cases"]) == model.stock_edges[row["bb"]], ("missing outcomes", row)
        )
        counts["stock_outcomes"] += len(row["cases"])
    for pc, x in b.code.items():
        if x.op in (13, 14, 15):
            check(
                model.native_edges[pc] == {False, True},
                ("unpaired predicate", x.site, model.native_edges[pc]),
            )
            counts["device_outcomes"] += 2
