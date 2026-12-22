"""Reconcile LRM1 with independent stock imports, THIR and drop-elaborated CFGs."""

from collections import Counter
import copy
from functools import lru_cache
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(HERE.parent / x)
    for x in (
        "lexer-instances",
        "lexer-mir",
        "typed-declarations",
        "borrowed-aggregates",
    )
]
from image import Image
import stock
import decisions
from validate import imported
from reader import Reader, check


def graph(owner, b, ref, counts):
    edges = {}
    anchors = {}
    callsites = {}
    for pc, x in b.code.items():
        edges[pc] = [i for i in (x.normal, x.other) if i]
        if x.op == 12:
            check(
                x.site not in callsites and x.imm[:2] == ref["calls"][x.site]["target"],
                ("call", owner, pc),
            )
            callsites[x.site] = pc
            anchors[pc] = "call " + str([x.site])
            check(x.unwind and b.code[x.unwind].op == 17, ("cleanup", owner, pc))
            if ref["calls"][x.site]["diverges"]:
                check(
                    not x.normal or b.code[x.normal].op == 18,
                    ("diverging call", owner, pc),
                )
        elif x.op == 16:
            anchors[pc] = "return"
        if x.op != 12:
            check(not x.unwind, ("unexpected cleanup", owner, pc))
        check(bool(x.other) == (13 <= x.op <= 15), ("switch", owner, pc))
        check(
            all(i in b.code and b.code[i].op != 17 for i in edges[pc]),
            ("edge", owner, pc),
        )
    check(callsites.keys() == ref["calls"].keys(), ("missing calls", owner))
    live = {}
    todo = [(b.entry, set(range(1, b.argc + 1)))]
    while todo:
        pc, assigned = todo.pop()
        if pc in live:
            assigned = assigned & live[pc]
            if assigned == live[pc]:
                continue
        live[pc] = assigned
        x = b.code[pc]
        for arg in x.args:
            check(arg.local in assigned, ("uninitialized", owner, pc, arg.local))
        consumed = {a.local for a in x.args if a.mode == 2 and not a.projection}
        outgoing = (assigned - consumed) | ({x.dst} if x.dst else set())
        todo.extend((dst, outgoing) for dst in edges[pc])
        if x.unwind:
            todo.append((x.unwind, assigned))
    check(
        set(live) == b.code.keys(), ("dead blocks", owner, b.code.keys() - live.keys())
    )
    truth = ref["ElaborateDrops"]
    check(
        not truth["counts"]["drop"]
        and stock.frontier(edges, [b.entry], anchors) == truth["entry"],
        ("entry", owner),
    )
    for call in truth["calls"].values():
        (site,) = call["sites"]
        check(
            stock.frontier(edges, edges[callsites[site]], anchors)
            == call["successors"],
            ("successor", owner, site),
        )
        check(call["cleanup"] in ("continue", "resume"), ("drop", owner, site))
        counts["calls"] += 1
    for pc, x in b.code.items():
        if x.op != 13:
            continue
        matches = [
            s
            for s in truth["switches"]
            if s["span"] == ref["spans"].get(x.args[0].site)
            and set(s["cases"]) == {"0", "otherwise"}
        ]
        if len(matches) == 1:
            for dst, expected in [(x.normal, "otherwise"), (x.other, "0")]:
                check(
                    stock.frontier(edges, [dst], anchors)
                    == matches[0]["outcomes"][expected],
                    ("switch", owner, pc),
                )
                counts["boolean_edges"] += 1


def operands(b, pc, x, q, ty, counts):
    nargs = (None, 1, 0, 0, 0, 1, 1, 2, 1, None, None, 2, None, 1, 1, 1, 1, 0, 0, 0)[
        x.op
    ]
    check(nargs is None or len(x.args) == nargs, ("arity", pc))
    dest = b.locals[x.dst][2]
    for a in x.args:
        check(
            1 <= a.mode <= 6
            and 0 < a.local < len(b.locals)
            and len(a.projection) <= 12,
            ("place", pc),
        )
        value = b.locals[a.local][2]
        if b.locals[a.local][0] == 2:
            check(
                a.projection[:2] == ((2, 0, 0), (4, 0, value[3])), "closure projection"
            )
        for i, (kind, index, aux) in enumerate(a.projection):
            counts["projections"] += 1
            if kind == 2:
                if i == 0 and b.locals[a.local][0] == 2:
                    continue
                if value is not None:
                    check(value[0] == 9, ("deref", x.site, pc))
                    value = value[-1][-1][1]
            elif kind == 4:
                check(value[0] == 13 and value[3] == aux, "environment")
                value = value[-1][-1][1][-1][index][1]
            elif kind == 3:
                check(
                    i + 1 < len(a.projection) and a.projection[i + 1][0] == 1,
                    "variant field",
                )
            else:
                check(kind == 1 and not aux, "field")
                value = value[-1][index][1] if value and value[0] == 8 else None
        check(value is None or a.ty == value, ("place type", x.site, pc))
    args = [a.ty for a in x.args]
    if x.op in (1, 16):
        check(args == [dest], ("result type", x.site))
    if x.op == 5:
        check(
            dest[0] == 9 and args == [dest[-1][-1][1]] and x.imm[0] in (1, 2, 3),
            "reference",
        )
    if x.op == 11:
        check(x.args[0].mode == 4 and args[0] == args[1], "store")
    if x.op == 13:
        check(
            args[0][0] == 1
            and x.imm[0] == (x.site if q.text(q.nodes[x.site][6]) == "Arm" else 0),
            "guard",
        )
        counts["guards"] += bool(x.imm[0])
    if x.op not in (9, 12):
        return
    if (
        x.op == 9
        and x.imm == (0, 0, 0)
        and dest[0] == 8
        and b.code[x.normal].site == x.site
    ):
        check(tuple((1, a, 0) for a in args) == dest[-1] == x.params, "packed tuple")
        return
    tag = q.text(q.nodes[x.site][7])
    order = q.children(x.site)
    if tag == "MethodCall" or (tag == "Call" and (x.op == 9 or not q.typed[x.site][5])):
        order = order[1:]
    actual = list(x.args)
    if x.op == 12 and x.imm[:2] == (2, 4861):
        (packed,) = [v for v in b.code.values() if v.op == 9 and v.normal == pc]
        check(
            len(actual) == 2
            and packed.dst == actual[1].local
            and x.params[-1][1] == actual[1].ty,
            "callback tuple",
        )
        actual = [actual[0], *packed.args]
        counts["rust_calls"] += 1
    check(order == [a.site for a in actual], ("operand order", x.site))
    check(
        [ty(q.sites[i][1]) for i in order] == [a.ty for a in actual],
        ("argument types", x.site),
    )
    if x.op == 12 and x.imm[2]:
        fn = x.imm[2]
        check(
            fn[0] == 12
            and fn[2:4] == x.imm[:2]
            and fn[-1] == x.params
            and fn == ty(q.sites[q.children(x.site)[0]][0]),
            "substitutions",
        )
    counts["ordered_args"] += len(order)


def execute_char(body, scalar):
    """Run the complete simple char predicate from locals and control flow."""
    locals_ = {1: scalar}
    pc = body.entry
    for _ in range(len(body.code)):
        x = body.code[pc]
        values = [locals_[a.local] for a in x.args]
        check(not any(p.projection for p in x.args), "unexpected projection")
        if x.op == 1:
            (locals_[x.dst],) = values
        elif x.op == 2:
            locals_[x.dst] = x.imm[0] | (x.imm[1] << 32)
        elif x.op == 15:
            pc = x.normal if values[0] == x.imm[0] | (x.imm[1] << 32) else x.other
            continue
        elif x.op == 16:
            return values[0]
        else:
            raise ValueError(("unsupported char predicate", x.op))
        pc = x.normal
    raise ValueError("unbounded char predicate")


def validate(r, q, refs, oracle, expected):
    counts = Counter()
    bodies, mir, memory, uses = oracle
    check(r.scalars == {9: ((2, 0, 0, 0, ()), 0, 0)}, "scalar")
    check(set(r.bodies) == set(bodies) and len(bodies) == 35, "exports")
    check(r.rows == {d: (p, root) for d, p, root, *_ in q.bodies}, "owners")
    check(Counter(r.pool.values()) == memory and len(memory) == 53, "allocations")
    actual = Counter(
        (k, x.imm[0]) for k, b in r.bodies.items() for x in b.code.values() if x.op == 4
    )
    check(actual == uses and sum(actual.values()) == 54, "literal owners")

    @lru_cache(None)
    def ty(i):
        return (
            *q.type_row(i)[:4],
            tuple((k, ty(v) if k == 1 else v, a) for k, v, a in q.type_args(i)),
        )

    closures = {}
    for owner, b in r.bodies.items():
        check(
            (b.parent, b.root) == r.rows[owner] and b.argc == bodies[owner][0],
            "arity or parent",
        )
        roles = [s[0] for s in b.locals]
        check(
            roles[: b.argc + 1]
            == [0] + ([2] if b.kind == 2 else []) + [1] * (b.argc - (b.kind == 2))
            and set(roles[b.argc + 1 :]) <= {3, 4, 5},
            "local roles",
        )
        counts["locals"] += len(roles)
        counts["blocks"] += len(b.code)
        graph(owner, b, refs[owner], counts)
        decisions.compare(q, b, refs[owner], counts)
        for pc, x in b.code.items():
            operands(b, pc, x, q, ty, counts)
            if x.op == 10:
                child = x.imm[0]
                c = r.bodies[child]
                env = b.locals[x.dst][2]
                check(
                    c.kind == 2
                    and c.parent == c.root == owner
                    and child not in closures
                    and bodies[child][-1] == bodies[owner][-1] + "::{closure#0}"
                    and env[:4] == (13, 0, 0, child)
                    and env[-1] == x.params
                    and c.locals[1][2] == env,
                    "closure owner",
                )
                check(len(x.captures) == len(x.args) == 1, "capture arity")
                ((cid, slot, base, use, root, place, stored, mutable),) = x.captures
                (arg,) = x.args
                check(
                    (cid, slot, base, root) == (child, 0, arg.site, arg.ty)
                    and place == root
                    and env[-1][-1][1][-1] == ((1, stored, 0),),
                    "capture field",
                )
                if b.kind == 1:
                    check(
                        use == 2
                        and not mutable
                        and arg.mode == 6
                        and stored[0:2] == (9, 1)
                        and stored[-1][-1][1] == root
                        and root[-1][-1][1][0] == 15
                        and ".0: &mut &mut F)" in mir[child],
                        "callback reference",
                    )
                else:
                    check(
                        use == 4
                        and mutable
                        and arg.mode == 2
                        and root == stored
                        and ".0: &str)" in mir[child],
                        "moved string",
                    )
                closures[child] = env
    check(
        set(closures) == {k for k, b in r.bodies.items() if b.kind == 2}
        and len(closures) == 3,
        "environments",
    )
    for owner, b in r.bodies.items():
        for x in b.code.values():
            if (
                x.op != 12
                or x.imm[0]
                or x.imm[1] not in r.bodies
                or r.bodies[x.imm[1]].kind != 1
            ):
                continue
            target = x.imm[1]
            subst = x.params[0][1]
            if subst[0] == 15:
                label = "F"
            else:
                child = subst[3]
                check(
                    subst == closures[child] and r.bodies[child].parent == owner,
                    "parent substitution",
                )
                label = "{closure@" + bodies[owner][-1] + "<F>::{closure#0}}"
            check(
                bodies[target][-1] + "::<" + label + ">(" in mir[owner],
                "imported substitution",
            )
            counts["generic_calls"] += 1
    check(
        counts["generic_calls"] == 4
        and counts["rust_calls"] == 4
        and counts["guards"] > 0,
        "generic or guard coverage",
    )
    (owner,) = [k for k, v in bodies.items() if v[-1] == "rustc_lexer::is_whitespace"]
    predicate = r.bodies[owner]
    # The predicate is a chain of equality switches. All non-literal scalars
    # form one equivalence class, so include a witness and all stock positives.
    literals = {x.imm[0] for x in predicate.code.values() if x.op == 15}
    for scalar in literals | expected | {0, 65, 0x10FFFF}:
        check(
            execute_char(predicate, scalar) == int(scalar in expected),
            ("predicate", scalar),
        )
    return dict(counts)


def controls(r, validate_one):
    result = {}

    def change(label, edits):
        bad = copy.copy(r)
        bad.bodies = dict(r.bodies)
        for owner, pc, x in edits:
            body = bad.bodies[owner]
            bad.bodies[owner] = body._replace(code={**body.code, pc: x})
        try:
            validate_one(bad)
        except ValueError as exc:
            result[label] = str(exc)
        else:
            raise ValueError(("mutation survived", label))

    calls = [
        (k, i, x) for k, b in r.bodies.items() for i, x in b.code.items() if x.op == 12
    ]
    k, i, x = next(a for a in calls if len(a[2].args) > 1)
    change("cleanup", [(k, i, x._replace(unwind=0))])
    change("order", [(k, i, x._replace(args=x.args[::-1]))])
    change("missing", [(k, i, x._replace(args=x.args[:-1]))])
    adapters = [
        (k, i, x)
        for k, i, x in calls
        if x.imm[0] == 0
        and x.params
        and x.params[0][1][0] == 13
        and r.bodies[x.imm[1]].kind == 1
    ]
    check(len(adapters) == 2, "generic adapter set")
    edits = []
    for (k, i, x), (_, _, peer) in zip(adapters, reversed(adapters)):
        fn = (*x.imm[2][:4], peer.params)
        edits.append((k, i, x._replace(params=peer.params, imm=(*x.imm[:2], fn))))
    change("parents", edits)
    k, i, x = next(
        (k, i, x) for k, b in r.bodies.items() for i, x in b.code.items() if x.op == 10
    )
    change("capture", [(k, i, x._replace(captures=()))])
    blocks = [(k, i, x) for k, b in r.bodies.items() for i, x in b.code.items()]
    for op, label in [(13, "boolean edges"), (14, "variant edges")]:
        k, i, x = next(t for t in blocks if t[2].op == op)
        change(label, [(k, i, x._replace(normal=x.other, other=x.normal))])
    for op, label in [(14, "selector"), (7, "operator"), (2, "literal")]:
        k, i, x = next(t for t in blocks if t[2].op == op)
        change(label, [(k, i, x._replace(imm=(*x.imm[:-1], 4000)))])
    k, i, x = next(
        (k, i, x)
        for k, i, x in blocks
        if x.op == 9
        and len(x.args) == 2
        and x.args[0].ty == x.args[1].ty
        and x.args[0].local != x.args[1].local
        and all(r.bodies[k].locals[a.local][0] == 3 for a in x.args)
    )
    swapped = tuple(a._replace(local=b.local) for a, b in zip(x.args, reversed(x.args)))
    change("swapped locals", [(k, i, x._replace(args=swapped))])
    return result


def compare(folder):
    q = Image(folder / "typed/QIN5.qin")
    refs = stock.collect(folder, q)
    decisions.load(folder, q, refs)
    oracle = imported(folder)
    expected = set(map(int, (folder / "client-output.out").read_text().splitlines()))

    def validate_one(r):
        return validate(r, q, refs, oracle, expected)

    result = {}
    reference = None
    for policy in ("typed", "resolved"):
        d = folder / policy
        raw = (d / "gpu.o").read_bytes()
        check(
            raw == (d / "cpu.o").read_bytes() == (d / "trace.o").read_bytes(),
            "physical parity",
        )
        r = Reader(raw)
        if reference:
            check(
                r.bodies == reference.bodies and r.scalars == reference.scalars,
                "boundary mismatch",
            )
        reference = r
        result[policy] = validate_one(r)
        result[policy]["controls"] = controls(r, validate_one)
        result[policy]["mir_bytes"] = len(raw) - len(r.elf)
    return result, reference


def main(root):
    results = {}
    results["original"], original = compare(root / "original")
    results["edited"], edited = compare(root / "edited")
    changed = [k for k, v in original.bodies.items() if v != edited.bodies[k]]
    check(changed == [66], ("change set", changed))
    results["changed"] = changed
    print(json.dumps(results, indent=2))
    (root / "parity.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
