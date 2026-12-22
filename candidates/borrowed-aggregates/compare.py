"""Cross-check terminal device records. None of the oracle inputs go into QIN4."""
from collections import Counter, defaultdict
import importlib.util
import re

from inputs import HERE, Image, require

spec = importlib.util.spec_from_file_location("stock", HERE.parent / "resident-analysis/oracle.py")
stock = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stock)

TYPES = {"bool": "Bool", "char": "Char", "usize": "Usize", "&str": "Str",
         "cursor::Cursor": "Record", "&cursor::Cursor": "Shared", "&mut cursor::Cursor": "Mut",
         "std::str::Chars": "Chars", "&std::str::Chars": "RefChars", "&mut std::str::Chars": "MutChars",
         "std::option::Option<char>": "Option", "std::option::Option<!>": "Residual",
         "std::ops::ControlFlow<std::option::Option<!>, char>": "Branch", "!": "Never"}
ARGS = {"[]": "none", "": "none", "[char]": "char", "['{erased}]": "erased",
        "[std::str::Chars<'{erased}>]": "chars"}
CALL = re.compile(r"Call \{\s+ty: FnDef\(DefId\((\d+):(\d+) ~ .*?Binder \{ value: (\[.*?\]),")


def ty(value):
    for pattern, result in [("Try::branch", "FnBranch"), ("FromResidual::from_residual", "FnResidual"),
                            ("Option::Some::", "FnSome")]:
        if value.startswith("FnDef(") and pattern in value:
            return result
    return TYPES[value.replace("cursor::Window", "cursor::Cursor")
                 .replace("<'{erased}>", "").replace("'{erased} ", "")]


def adjustment(value):
    if not value:
        return "none"
    if value.startswith("[Deref(Builtin)"):
        return "reborrow" if "Borrow(" in value else "deref"
    if value.startswith("[Borrow(Ref("):
        return "borrow_mut" if "Ref(Mut" in value else "borrow"
    require(value == "[NeverToAny -> char]", value)
    return "never"


def stock_facts(folder):
    typed = Image(folder / "TYPED.qin")
    thir = (folder / "thir-tree.out").read_text()
    scopes = list(stock.SCOPE.finditer(thir))
    by_id = {}
    for j, scope in enumerate(scopes):
        end = scopes[j + 1].start() if j + 1 < len(scopes) else len(thir)
        key = tuple(map(int, scope.groups()[1:]))
        by_id[key] = (scope[1], CALL.search(thir, scope.end(), end))
    result = {}
    methods = 0
    for i, (n, v) in enumerate(zip(typed.nodes, typed.typed, strict=True)):
        if typed.text(n[6]) != "Expr":
            continue
        before, after = ty(typed.text(v[0])), ty(typed.text(v[1]))
        args = ARGS[typed.text(v[7])]
        if n[:2] in by_id:
            adjusted, call = by_id[n[:2]]
            require(adjusted == typed.text(v[1]), (i, adjusted, typed.text(v[1])))
            if typed.text(n[7]) == "MethodCall":
                require(call and (int(call[1]), int(call[2]), ARGS[call[3]]) == (*v[4:6], args),
                        (i, call, v[4:6], args))
                methods += 1
        else:
            # THIR folds Some's function item into an aggregate constructor.
            require(before == "FnSome", (i, n, before))
        result[i] = [before, after, adjustment(typed.text(v[3])), *map(str, v[4:6]), args, str(v[8])]
    require((len(result), len(by_id), methods) == (49, 48, 11), (len(result), len(by_id), methods))
    return result


def compare(folder, lines):
    expected = stock_facts(folder)
    facts = {}
    code = defaultdict(dict)
    for line in lines:
        if line.startswith("fact "):
            _, node, *values = line.split()
            i = int(node)
            require(i not in facts and expected.get(i) == values, (i, expected.get(i), values))
            facts[i] = values
        if line.startswith("mir "):
            _, owner, step, node, op, a, b = line.split()
            code[int(owner)][int(step)] = (int(node), op, int(a), int(b))
    require(expected == facts, ("missing", expected.keys() - facts.keys()))
    mir = (folder / "mir.out").read_text()
    bodies = re.split(r"^fn .*?::(\w+)\(", mir, flags=re.M)
    stock_body = dict(zip(bodies[1::2], bodies[2::2], strict=True))
    image = Image(folder / "DECLS.qin")
    counts = Counter()
    for owner, _, _, decl, *_ in image.bodies:
        name = image.text(image.nodes[decl][8])
        ops = code[owner]
        require(ops and len(ops) == max(ops), (name, ops))
        if name not in stock_body:
            require(f"const {name}: char" in mir, name)
            continue
        body = stock_body[name]
        borrowed = re.findall(r"^\s*_\d+ = &(mut )?", body, re.M)
        loans = [(step, op) for step, (_, op, _, _) in ops.items() if op in ("Borrow", "BorrowMut")]
        require([s for _, s in loans] == ["BorrowMut" if m else "Borrow" for m in borrowed],
                (name, loans, borrowed))
        live = set()
        for step, (node, op, a, b) in ops.items():
            counts[op] += 1
            if op in ("Borrow", "BorrowMut"):
                require(facts[node][2] in (["borrow_mut"] if op == "BorrowMut" else ["borrow", "reborrow"]),
                        (node, op))
                live.add(step)
            elif op == "EndLoan":
                live.remove(a)
            elif op == "BranchNone":
                require(not live and step < b <= len(ops) and
                        any(ops[j][1] == "Return" for j in range(step + 1, b)) and
                        any(ops[j][1] == "Return" for j in range(b, len(ops) + 1)), ops)
                edges = re.search(r"switchInt\(.*?\) -> \[0: (bb\d+), 1: (bb\d+),", body)
                require(edges and "as Try>::branch" in body, body)
                for target, path in zip(edges.groups(), ["::Some(", "::from_residual("], strict=True):
                    require(path in body.split(target + ": {")[1].split("}")[0], (name, target, path))
            elif op == "Return":
                require(not live, (name, live))
        require(not live and "drop(" not in body and
                sum(v[1] == "BranchNone" for v in ops.values()) == body.count("switchInt("), name)
    require(len(stock_body) == 7 and counts["BranchNone"] == 1, counts)
    return dict(expressions=len(facts), adjusted_stock_scopes=48, methods=11,
                adjustments=Counter(v[2] for v in facts.values()), operations=counts)
