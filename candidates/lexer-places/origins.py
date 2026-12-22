"""Pair loan identities by control and operand evidence independent of liveness."""

from collections import defaultdict, Counter
from pathlib import Path
import re
import runpy

HERE = Path(__file__).resolve().parent
reference = runpy.run_path(str(HERE.parent / "lexer-loans/compare.py"))
stock = reference["stock"]
diag = reference["diagnostic"]
from inputs import require
from events import active


def short(line):
    return stock.span(line).split("/")[-1]


def group(rows):
    by = defaultdict(list)
    for k, v in rows.items():
        by[v].append(k)
    return by


def live(mask):
    return {i for i in range(mask.bit_length()) if mask >> i & 1}


class Frame:
    def __init__(self, d, q, ref, body):
        self.q = q
        self.ref = ref
        self.d = d
        self.b, self.es, self.ls = body
        name = self.name = ref["path"].replace("::", "-")
        path = d / "nll" / ("rustc_lexer." + name + ".-------.nll.0.mir")
        self.debug = {
            m[2]: m[1]
            for m in re.finditer(r"^ +debug (\w+) => (.+?);", path.read_text(), re.M)
        }
        self.lines = reference["scopes"](path)
        self.code = {p: s.partition(" //")[0].strip() for p, s in self.lines.items()}
        self.blocks = stock.read_mir(path)
        self.oracle = diag["oracle"](
            path.with_name(path.name.replace("nll.0.mir", "borrows.borrowck.dot"))
        )
        require(self.lines.keys() == self.oracle.keys(), name)
        self.edges = {}
        for bb, i in self.lines:
            block = self.blocks[bb]
            self.edges[bb, i] = (
                [(bb, i + 1)]
                if i + 1 < len(block["code"])
                else [(s, 0) for s in block["normal"]]
            )
        self.native = {
            pc: [n for n in (e.x.next, e.x.other) if n] for pc, e in self.es.items()
        }
        self.calls = {}
        if "calls" in ref:
            calls = stock.summarize(self.blocks, ref)["calls"]
            for bb, c in calls.items():
                (site,) = c["sites"]
                self.calls[bb, len(self.blocks[bb]["code"]) - 1] = site
        else:
            # THIR cannot be requested after a stock borrow error. Only the
            # edited function uses this fallback. Call spans must be unique.
            by = group(
                {e.x.site: self.span(e.x.site) for e in self.es.values() if e.x.op == 1}
            )
            for bb, b in self.blocks.items():
                if b["kind"] == "call":
                    (site,) = by[b["span"].split("/")[-1]]
                    self.calls[bb, len(b["code"]) - 1] = site
        self.sites = {pc: e.x.site for pc, e in self.es.items() if e.x.op == 1}
        require(Counter(self.calls.values()) == Counter(self.sites.values()), name)
        self.issued = {
            int(loan[2:]): diag["point"](at)
            for _, loan, at in diag["fact"](d / "facts" / name, "loan_issued_at")
        }
        self.starts = {k: self.cut(l) for k, l in self.ls.items()}

    def span(self, site):
        return reference["span"](self.q, self.d, site)

    def cut(self, loan):
        if loan.stored:
            # MIR constructs directly in the binding. The destination-passing
            # graph first computes the reference and then installs it. No
            # other access or control edge may intervene.
            e = self.es[loan.pc]
            while e.x.op != 26:
                require(e.x.op in (14, 4, 27) and len(e.edges) == 1, e)
                e = self.es[e.x.next]
            require(e.binding == loan.binding and e.x.next == loan.start, e)
            return e.pc
        if loan.cause in (2, 3):
            guard = self.es[loan.pc]
            require(
                guard.guard == guard.x.site
                and guard.test == self.q.children(guard.x.site)[1],
                guard,
            )
            return 3 * guard.test + 1
        return loan.pc

    def identities(self):
        # A guard's loan is issued before testing, even when the LIR records
        # the origin on its terminal branch. Do not use any solved active masks.
        orig = {}
        for i, p in self.issued.items():
            stmt = self.code[p]
            kind = "fake" if "&fake" in stmt else "mut" if "&mut" in stmt else "shared"
            orig[i] = (
                short(self.lines[p]),
                kind,
                tuple(stock.frontier(self.edges, [p], self.calls)),
            )
        native = {}
        for k, l in self.ls.items():
            kind = "fake" if l.cause == 2 else "mut" if l.mode > 1 else "shared"
            native[k] = (
                self.span(l.site),
                kind,
                tuple(stock.frontier(self.native, [self.starts[k]], self.sites)),
            )
        aa, bb = group(orig), group(native)
        require(
            Counter(orig.values()) == Counter(native.values()),
            (
                self.name,
                Counter(orig.values()) - Counter(native.values()),
                Counter(native.values()) - Counter(orig.values()),
            ),
        )
        proof = {}
        for key, ids in aa.items():
            if len(ids) == 1:
                (k,) = bb[key]
                proof[k] = (ids[0], "frontier")
                continue
            require(len(ids) == 2, key)
            regs = {self.code[self.issued[i]].split(" = ")[0]: i for i in ids}
            (block,) = {self.issued[i][0] for i in ids}
            require(len(regs) == 2, key)
            if all(self.ls[k].cause == 1 for k in bb[key]):
                (closure,) = [
                    s
                    for s in self.blocks[block]["code"]
                    if " = {closure@" in s and all(f"move {reg}" in s for reg in regs)
                ]
                fields = re.findall(r"(\w+): move (_\d+)", closure)
                for k in bb[key]:
                    l = self.ls[k]
                    name, reg = fields[l.slot]
                    require(
                        self.debug[self.code[self.issued[regs[reg]]].split("&")[1][:-1]]
                        == name
                        == self.q.text(self.q.nodes[l.base][8]),
                        (closure, l, name),
                    )
                    proof[k] = (regs[reg], "capture slot")
            elif key[1] == "mut":
                (child,) = [i for i in ids if "(*" in self.code[self.issued[i]]]
                parent = regs[
                    re.search(r"\(\*(_\d+)\)", self.code[self.issued[child]])[1]
                ]
                (first,) = [
                    k for k in bb[key] if self.es[self.ls[k].pc].x.a != self.ls[k].site
                ]
                (second,) = [k for k in bb[key] if k != first]
                a, b = (self.es[self.ls[k].pc] for k in (first, second))
                require(
                    self.issued[parent] < self.issued[child]
                    and a.x.site == b.x.a
                    and self.es[a.x.next].x.op == 15
                    and self.es[a.x.next].x.next == b.pc
                    and b.path
                    and b.path[-1].kind == 2,
                    (a, b),
                )
                proof[first] = (parent, "reference")
                proof[second] = (child, "reborrow")
            else:
                (site,) = key[2]
                args = re.findall(r"move (_\d+)", self.blocks[block]["code"][-1])
                require(set(args) == regs.keys() and len(args) == 2, key)
                call = self.es[3 * site + 2].x
                require(call.op == 1 and call.count == 2, call)
                for k in bb[key]:
                    side = [call.a, call.b].index(self.ls[k].site)
                    reg = args[side]
                    var = self.code[self.issued[regs[reg]]].split("&")[1][:-1]
                    source = self.es[self.ls[k].pc]
                    require(
                        self.debug[var] == self.q.text(self.q.nodes[source.base][8]),
                        (self.name, var, source),
                    )
                    proof[k] = (regs[reg], "call operand")
        require(
            set(proof) == set(self.ls)
            and Counter(i for i, _ in proof.values()) == Counter(self.issued.keys()),
            self.name,
        )
        return proof, orig

    def checkpoints(self, proof):
        # Compare actual identities instead of span multisets. Simultaneous
        # guard or capture issues compare at the common entry and exit.
        physical = {k: i for k, (i, _) in proof.items()}
        values = {
            pc: {physical[k] for k in active(e, self.ls)} for pc, e in self.es.items()
        }
        pairs = {p: 3 * site + 2 for p, site in self.calls.items()}
        misses = []
        for pt, pc in pairs.items():
            expected = live(self.oracle[pt][1])
            if expected != values[pc]:
                misses.append(("call", pt, pc, sorted(expected), sorted(values[pc])))
        for pc, keys in group(self.starts).items():
            ids = {physical[k] for k in keys}
            for i in ids:
                pt = self.issued[i]
                expected = live(self.oracle[pt][1]) - ids
                actual = values[pc] - ids
                if expected != actual:
                    misses.append(("issue", pt, pc, sorted(expected), sorted(actual)))
        return values, misses
