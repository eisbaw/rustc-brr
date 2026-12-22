"""Offline stock, typed and inferred comparisons. No worker consumes this module."""
from collections import Counter
import os
import re
from projection import HERE, Image, control, invoke, native, projection, require, sha

# Reviewed output of the pristine stage1 metadata reader, including generic
# signatures, competing implementations and Iterator/Try associated types.
SCHEMA = "b1c00c45cf8cfd87eded118bb6b42b7e9c10f397a55681adf277e4d96851668e"


def external(root, *, source=HERE / "core.rs", schema=SCHEMA, reader_flags=()):
    tool = root / "read-core"
    sysroot = control.SYSROOT.parent
    stage0 = sysroot / "stage0-sysroot"
    libs = stage0 / "lib/rustlib/aarch64-unknown-linux-gnu/lib"
    driver = sysroot / "stage1/lib"
    llvm = sysroot / "ci-llvm/lib"
    invoke(root, "build-core", [sysroot / "stage0/bin/rustc", "--sysroot", stage0,
           "--edition=2024", source, *reader_flags, "-L", driver, "-L", llvm, "-o", tool],
           extra={"RUSTC_BOOTSTRAP": "1"})
    empty = root / "empty.rs"
    empty.write_bytes(b"")
    paths = [str(libs), str(driver), str(llvm), os.environ.get("LD_LIBRARY_PATH", "")]
    invoke(root, "core", [tool, "--sysroot", control.SYSROOT, "--crate-type", "lib", empty],
           extra={"LD_LIBRARY_PATH": ":".join(paths)})
    raw = (root / "core.out").read_bytes()
    require(sha(raw) == schema, "pinned core declarations or implementations changed")
    return dict(schema=sha(raw), reader=sha(tool.read_bytes()))


def stock(d, q, core):
    """Check selected methods, callee signatures, substitutions and captures."""
    inventory = native.lowering.stock.thir(d, q)
    originals = set(native.BODIES)
    root, = [b for b, v in inventory.items() if v["path"] == "unescape::unescape_char"]
    reached, stack = set(), [root]
    while stack:
        owner = stack.pop()
        if owner in reached:
            continue
        reached.add(owner)
        stack.extend(v[1] for v in (r["target"] for r in inventory[owner]["calls"].values()) if not v[0])
        stack.extend(b[0] for b in q.bodies if b[2] == owner)
    require(reached == originals, reached)

    rows = (d / "stock-thir.out").read_text()
    expected = {(int(m[2]), int(m[3])): m[1] for m in projection.thir.SCOPE.finditer(rows)}
    counted = Counter()
    external = set()
    for i, n in enumerate(q.nodes):
        if n[0] not in reached or q.text(n[6]) != "Expr":
            continue
        counted["expressions"] += 1
        if n[:2] in expected:
            require(expected[n[:2]] == q.text(q.typed[i][1]),
                    (i, n[:2], expected[n[:2]], q.text(q.typed[i][1])))
            counted["scopes"] += 1
        else:
            require(n[11] == 2 and n[12] in (44822, 45243, 45246) and
                    q.text(q.nodes[n[2]][7]) == "Call", ("missing scope", i))
            external.add(n[12])
            counted["constructors"] += 1

    for owner in reached:
        for i, call in inventory[owner]["calls"].items():
            sig = call["signature"]
            cr, target = call["target"]
            if cr:
                external.add(target)
            if q.typed[i][5]:
                require((cr, target) == q.typed[i][4:6], (i, call))
                args = q.text(q.typed[i][7]) or "[]"
                require("Binder { value: " + args + ", bound_vars:" in sig, (i, sig, args))
                counted["selected"] += 1
            else:
                callee = q.children(i)[0]
                require(q.text(q.typed[callee][0]) == sig, (i, callee, sig, q.text(q.typed[callee][0])))
                counted["direct"] += 1
    require(all(any(s.startswith(f"fn {t} ") for s in core) for t in external), external)
    for c in q.candidates:
        if c[1] in external:
            require(f"fn {c[1]} {c[8]} {q.text(c[5])} {q.text(c[7])}" in core, c)
            counted["declared_methods"] += 1

    # These two closures use whole locals by shared reference. Derive
    # their identities and capture order from pristine THIR upvars.
    upvars = {}
    for c in re.finditer(r"closure_id: DefId\(0:(\d+) .*?\n +args: .*?\n +upvars: (.*?)\n +movability:", rows, re.S):
        if int(c[1]) not in reached:
            continue
        parts = re.split(r"^ +id: LocalVarId\(HirId\(DefId\(0:(\d+) ~ .*?\)\.(\d+)\)\)", c[2], flags=re.M)
        for k in range(0, len(parts) - 1, 3):
            part, parent, local = parts[k:k+3]
            require("borrow_kind: Shared" in part, part[-300:])
            upvars[int(c[1]), k//3] = (int(parent), int(local)), re.search(r"^ +ty: (.+)$", part, re.M)[1]
    for owner, slot, site, mode, _, _, _, _, count, *_ in q.captures:
        if owner in reached:
            base, ty = upvars.pop((owner, slot))
            require(base == q.nodes[site][:2] and mode == 1 and not count and
                    ty == "&'{erased} " + q.text(q.typed[site][0]), (owner, slot, site))
            counted["captures"] += 1
    require(not upvars and counted["captures"] >= 2 and counted["selected"] >= 34, counted)
    return dict(counted, external=sorted(external), reached=sorted(reached))


class Comparison:
    """Compare structural graphs modulo arena allocation and row order."""

    def __init__(self, data, bodies=native.BODIES):
        self.bodies = set(bodies)
        self.data = data

    def params(self, start, count, depth=0):
        rows = self.data["parameters"][start:start + count]
        require(len(rows) == count, (start, count))
        return tuple((kind, self.ty(value, depth + 1) if kind == 1 else value, aux)
                     for kind, value, aux in rows)

    def ty(self, index, depth=0):
        if not index:
            return None
        require(0 < index <= len(self.data["types"]) and depth < 24, (index, depth))
        tag, aux, crate, definition, start, count = self.data["types"][index - 1]
        require(tag, ("unknown type", index))
        return tag, aux, crate, definition, self.params(start, count, depth)

    def site(self, index):
        before, after, first, count = self.data["sites"][index]
        return self.ty(before), self.ty(after), self.params(first, count)

    def capture(self, row):
        owner, slot, site, kind, root, place, stored, _, length, mut, path, cause = row
        require(length == 0, row)
        return owner, slot, site, kind, self.ty(root), self.ty(place), self.ty(stored), mut, path, cause

    def tables(self, selected):
        return dict(
            targets=sorted((s, cr, f) for s, cr, f in self.data["targets"] if s in selected),
            fields=sorted((s, field) for s, field in self.data["fields"] if s in selected),
            captures=sorted(self.capture(r) for r in self.data["captures"] if r[0] in self.bodies),
            bindings=sorted((*r[:4], self.ty(r[4])) for r in self.data["bindings"] if r[0] in selected),
            adjustments=sorted((s, *r[:2], self.ty(r[2]), *r[3:])
                               for s, *r in self.data["adjustments"] if s in selected),
        )

    def instructions(self, q):
        # Adjustment PCs follow all fixed site and body slots. Re-key them
        # by adjusted site and occurrence within the adjustment sequence.
        start = 1 + 3 * (len(q.nodes) + len(q.bodies))
        labels, offsets = {}, Counter()
        for j, (s, *_) in enumerate(self.data["adjustments"]):
            labels[start + j] = (s, offsets[s])
            offsets[s] += 1

        def pc(index):
            return index if index < start else labels[index]

        result = {}
        for address, *values in self.data["instructions"]:
            op = native.lowering.verify.Op(*values)
            if op.body not in self.bodies or not op.op:
                continue
            location = pc(address)
            require(location not in result, location)
            first = op.first
            if op.op == 17:
                captures = self.data["captures"][op.first:op.first + op.count]
                first = tuple((c[0], c[1]) for c in captures)
            result[location] = op._replace(ty=self.ty(op.ty), first=first, next=pc(op.next),
                                           other=pc(op.other), unwind=pc(op.unwind))
        return result


def compare(d, data, bodies=native.BODIES):
    q = Image(d / "QIN5.qin")
    untyped = Image(d / "QIN4.qin")
    for field in ("nodes", "bodies", "edges", "operands", "traits", "args", "owners"):
        require(getattr(q, field) == getattr(untyped, field), field)
    lir = native.lowering.verify.Module(d / "typed.lir")
    control = dict(vars(q), targets=[(s, *t[4:6]) for s, t in enumerate(q.typed) if t[5]],
                   instructions=[[j, *op] for j, op in enumerate(lir.ops) if op.op])
    left, right = Comparison(control, bodies), Comparison(data, bodies)
    owners = set(bodies)
    selected = {i for i, n in enumerate(q.nodes) if n[0] in owners}
    counted = Counter()
    require(len(data["sites"]) == len(q.sites), "site count")
    for i in sorted(selected):
        n = q.nodes[i]
        kind = q.text(n[6])
        a, b = left.site(i), right.site(i)
        require(a == b, (i, n[:2], kind, q.text(n[7]), a, b))
        if a[0]:
            counted[kind] += 1
            counted["nonempty_args"] += int(bool(a[2]))
    expected, actual = left.tables(selected), right.tables(selected)
    for k in expected:
        require(expected[k] == actual[k], (k, list(set(expected[k]) - set(actual[k]))[:2],
                                          list(set(actual[k]) - set(expected[k]))[:2]))
        counted[k] = len(actual[k])
    fns = {r[0]: tuple(r[:6]) for r in data["functions"] if r[0] in owners}
    require(fns == {f.owner: f[:6] for f in lir.functions if f.owner in owners}, fns)
    a, b = left.instructions(q), right.instructions(q)
    require(a.keys() == b.keys(), (len(a), len(b), list(a.keys() ^ b.keys())[:5]))
    for pc, op in a.items():
        require(op == b[pc], (pc, op, b[pc]))
    return dict(counted, instructions=len(a), bodies=len(fns))
