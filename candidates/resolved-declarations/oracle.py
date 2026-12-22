"""Read the pinned rustc HIR debug printer independently of the QIN producer."""
from collections import Counter
import importlib.util
from pathlib import Path
import re

spec = importlib.util.spec_from_file_location("query_inventory", Path(__file__).parents[1] / "query-input/run.py")
inventory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inventory)
require = inventory.require

HIR = re.compile(r"HirId\(DefId\(0:(\d+) ~ .*\)\.(\d+)\)")
DEF = re.compile(r"DefId\((\d+):(\d+) ~ (\w+)\[")
MAX = (1 << 32) - 1


class Entry:
    """Indentation tree of one stock -Zunpretty=hir-tree record."""
    def __init__(self, line):
        self.line = line
        self.children = []
        self.idx = None
        self.tag = line.split(": ", 1)[-1].split(" ", 1)[0].rstrip("(,")

    def field(self, name):
        return next((e for e in self.children if e.line.startswith(name + ": ")), None)

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()

    def find(self, tag):
        return next(e for e in self.walk() if e.tag == tag and e.line.endswith(" {"))

    def operands(self, *tags):
        # Stop at the next actual HIR node. Non-node wrappers such as Some
        # and argument lists must preserve their printer order.
        for child in self.children:
            if child.idx is None:
                yield from child.operands(*tags)
            elif child.tag in tags:
                yield child


def parse(tree, index):
    root = Entry("")
    stack = [root]
    for line in tree.splitlines():
        content = line.lstrip()
        if not content or content[0] in "})]":
            continue
        level = (len(line) - len(content)) // 4
        del stack[level+1:]
        require(len(stack) == level + 1, content)
        parent = stack[-1]
        entry = Entry(content)
        parent.children.append(entry)
        stack.append(entry)
        if content.startswith(("hir_id: ", "hir_ref_id: ")) and parent.tag != "BodyId":
            owner, local = map(int, HIR.search(content).groups())
            parent.idx = index[owner, local]
    return root


def address(item):
    return tuple(map(int, HIR.search(item.line).groups()))


def inventory_nodes(tree, image):
    index = {tuple(n[:2]): i for i, n in enumerate(image.nodes)}
    owners = {o: (first, count) for o, _, first, count, _ in image.owners}
    require(len(owners) == len(image.owners) and len(index) == len(image.nodes), "duplicate identity")
    root = parse(tree, index)
    require(len(root.children) == len(owners), "stock owner count")
    bodies, nodes = {}, {}
    for section in root.children:
        owner = int(DEF.match(section.line)[2])
        first, count = owners.pop(owner)
        item = section.field("node").field("node").children[0]
        item.idx = first
        parents = [re.fullmatch(r"\((\d+), (\d+)\),", c.line)
                   for t in section.children for c in t.children]
        parents = [tuple(map(int, m.groups())) for m in parents if m]
        require(len(parents) == count, f"node count owner {owner}")
        for local, parent in parents:
            node = image.nodes[first + local]
            require(tuple(node[:2]) == (owner, local) and (not local or node[2] == first + parent),
                    f"node address or parent {owner}/{local}")
        for e in section.walk():
            if e.idx is not None:
                require(e.idx not in nodes, f"repeated node {e.idx}")
                nodes[e.idx] = e
            if e.tag == "Body" and e.line.endswith(" {"):
                value = e.field("value").idx
                require(index[owner, int(e.line.split(':')[0])] == value, e.line)
                bodies[value] = [p.field("pat").idx for p in e.field("params").children]
    require(len(bodies) == len(image.bodies) and set(bodies) == {b[4] for b in image.bodies},
            "stock body values")
    for d, parent, root, decl, value, count, kind in image.bodies:
        owner = image.nodes[value][0]
        require(len(bodies[value]) == count and owner == root, f"typeck root or parameter count {d}")
        if image.text(kind) == "Closure":
            closure = nodes[decl].find("Closure")
            require(int(DEF.search(closure.field("def_id").line)[2]) == d and parent == owner
                    and index[address(closure.field("body").field("hir_id"))] == value, f"closure {d}")
        else:
            require(owner == d and index[owner, 0] == decl, f"body {d}")
    return nodes, bodies, index


def expected_edges(e, bodies, index):
    """Project the stock tree's nested syntax into ordered operand IDs."""
    kind = e.field("kind")
    op = kind.tag if kind else None
    ids = lambda *tags: [x.idx for x in e.operands(*tags)]
    if e.tag == "Expr":
        if op == "Closure":
            body = kind.find("Closure").field("body")
            value = index[address(body.field("hir_id"))]
            return [*bodies[value], value]
        if op == "MethodCall":
            return ids("PathSegment", "Expr")
        if op == "Struct":
            return [f.field("expr").idx for f in e.operands("ExprField")]
        if op == "Cast":
            return ids("Expr", "Ty")
        return ids("Expr", "Arm", "Pat", "Block")
    if e.tag == "Pat":
        return ids("Pat", "PatField", "PatExpr")
    if e.tag in ("Arm", "Block", "Param", "PatField", "ExprField"):
        return ids("Expr", "Pat", "Stmt")
    if e.tag == "Stmt":
        if op == "Let":
            stmt = kind.find("LetStmt")
            return [n.idx for tag in ("Pat", "Expr", "Ty") for n in stmt.operands(tag)]
        return ids("Expr")
    if e.tag == "FieldDef":
        return ids("Ty")
    if e.tag == "Variant":
        return ids("FieldDef")
    if e.tag == "Ty" and op in ("Ref", "Tup"):
        return ids("Lifetime", "Ty")
    if e.tag in ("Item", "ImplItem"):
        if op == "Fn":
            value = index[address(kind.find("BodyId").field("hir_id"))]
            decl = kind.find("FnDecl")
            inputs = [p.idx for p in decl.field("inputs").children]
            pairs = zip(bodies[value], inputs, strict=True)
            out = [p.idx for p in decl.field("output").operands("Ty")]
            params = [p.idx for p in e.find("Generics").field("params").children]
            return [i for pair in pairs for i in pair] + out + params
        if op == "Struct":
            return ids("FieldDef")
        if op == "Enum":
            return ids("Variant")
        if op == "Const":
            return ids("Ty")
    return []


def resolution(e, index):
    # Non-local DefIndex values are only comparable within the same sysroot.
    # The complete stock tree comparison checks their fully-qualified paths.
    res = None
    kind = e.field("kind")
    if e.tag == "PathSegment":
        res = e.field("res")
    elif e.tag == "TraitRef":
        res = e.field("path").field("res")
    elif e.tag == "Item" and kind.tag == "Impl":
        trait = kind.find("Impl").field("of_trait")
        if trait.children:
            res = trait.find("TraitRef").field("path").field("res")
    elif e.tag in ("Ty", "Pat", "PatExpr", "Expr") and kind.tag in ("Path", "Struct", "TupleStruct"):
        path = kind.children[0]
        if path.tag == "Resolved":
            res = path.children[1].field("res")
    if not res:
        return (0, 0, 0)
    if res.tag == "Local":
        return (2, 0, index[address(res.children[0])])
    if res.tag in ("Err", "PrimTy"):
        def scalar(x):
            inner = "".join(map(scalar, x.children))
            return x.tag + ("(" + inner + ")" if inner else "")
        return (6, 0, scalar(res))
    d = next(DEF.search(x.line) for x in res.children if DEF.search(x.line))
    tag = {"Def": 1, "SelfTyParam": 3, "SelfTyAlias": 4, "SelfCtor": 5}[res.tag]
    return (tag, int(d[1]), int(d[2]))


def verify_node(image, i, e, index):
    node = image.nodes[i]
    kind = image.text(node[6])
    require(kind == {"FieldDef": "Field", "Mod": "Crate"}.get(e.tag, e.tag), f"node kind {i}")
    op = e.field("kind")
    if kind in ("Pat", "Expr", "Stmt", "Ty"):
        require(op.tag == image.text(node[7]), f"opcode {i}")
    expected = resolution(e, index)
    observed = tuple(node[10:13])
    if observed[0] == 6:
        observed = (*observed[:2], image.text(observed[2]))
    require(expected == observed, f"path {i} {e.line} expected {expected}, got {observed}")
    name = None
    if kind in ("Variant", "Field", "PathSegment", "ExprField", "PatField"):
        name = e.field("ident").line.split(": ", 1)[1]
    if kind == "Expr" and op.tag == "Field":
        name = op.children[1].line
    if kind == "Pat" and op.tag == "Binding":
        name = op.children[2].line
        require(node[9] == index[address(op.children[1])], f"binding target {i}")
    if kind == "Stmt" and op.tag == "Let":
        stmt = op.find("LetStmt")
        flags = tuple(int(stmt.field(k).tag == "Some") for k in ("init", "ty"))
        require(tuple(image.operands[i][2:4]) == flags, f"initializer or written type {i}")
    if kind == "Expr" and op.tag == "Closure":
        closure = op.find("Closure")
        capture = {"Ref": 1, "Value": 2}[closure.field("capture_clause").tag]
        definition = int(DEF.search(closure.field("def_id").line)[2])
        require(image.operands[i][3] == capture and node[9] == image.decls[i][0] == definition,
                f"closure identity or capture mode {i}")
    if name:
        require(image.text(node[8]) == name.rsplit("#", 1)[0], f"identifier {i} {name}")
    if kind in ("Variant", "Field", "GenericParam"):
        d = int(DEF.search(e.field("def_id").line)[2])
        require(image.decls[i][0] == d, f"declaration {i}")
        if kind == "Variant":
            data = e.field("data")
            tag = {"Unit": 1, "Tuple": 2, "Struct": 3}[data.tag]
            ctor = MAX
            if tag != 3:
                ctor = int(DEF.match(data.children[-1].line)[2])
                require(image.decls[index[address(data.children[-2])]][0] == ctor, f"constructor {i}")
            require(tuple(image.operands[i][2:]) == (tag, d, ctor), f"variant identity {i}")
        if kind == "GenericParam":
            elided = op.tag == "Lifetime" and op.field("kind").tag == "Elided"
            require(node[9] == d and image.text(node[7]) == ("Elided" if elided else op.tag),
                    f"generic parameter {i}")
    elif kind == "Lifetime":
        require(image.text(image.decls[i][3]).split("/", 1)[0] == e.field("syntax").tag,
                f"lifetime syntax {i}")
        if op.tag == "Param":
            require(node[9] == int(DEF.match(op.children[0].line)[2]), f"lifetime target {i}")
    elif kind == "Item" and op.tag == "Impl":
        require(node[9] == op.find("Impl").field("self_ty").idx, f"impl receiver {i}")
    if node[1] == 0:
        require(image.decls[i][0] == node[0], f"owner declaration {i}")


def check(stock, image, diagnostic, invoke_elision=True):
    require(inventory.normalized(stock) == inventory.normalized(diagnostic), "stock HIR differs")
    nodes, bodies, index = inventory_nodes(diagnostic, image)
    text = image.text
    spans = inventory.check_fields(stock, image.nodes, text, image.files, image.args)
    counts = Counter()
    for i, e in nodes.items():
        verify_node(image, i, e, index)
        first, n = image.operands[i][:2]
        expected = expected_edges(e, bodies, index)
        actual = list(image.edges[first:first+n])
        require(expected == actual, f"operand order {i} {e.line}: {expected} != {actual}")
        counts[e.tag] += 1
        counts["operand_edges"] += len(actual)
        counts["resolved"] += bool(image.nodes[i][10])
        counts["methods"] += text(image.nodes[i][7]) == "MethodCall"
    for i, node in enumerate(image.nodes):
        if i not in nodes:
            require(text(node[6]) in ("Ctor", "NestedUseTree") and not image.operands[i][1],
                    f"unaccounted node {i}")
    counts.update(owners=len(image.owners), bodies=len(bodies), roots=len({b[2] for b in image.bodies}),
                  spans=spans, argument_edges=len(image.args))
    if invoke_elision:
        # Keep the same target and change only whether the lifetime was written.
        changed = list(image.args)
        i = next(i for i, edge in enumerate(changed) if edge[2] == 5)
        changed[i] = (*changed[i][:2], 1)
        try:
            inventory.check_fields(stock, image.nodes, text, image.files, changed)
        except RuntimeError as err:
            require("path arguments differ" in str(err), str(err))
            counts["elision_mutation_rejected"] = 1
        else:
            raise RuntimeError("missed elided lifetime")
    return dict(counts)
