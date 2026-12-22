#!/usr/bin/env python3
"""Offline comparison of stock MIR decision trees and the native compiler's LIR."""
import argparse
from collections import Counter, defaultdict
from itertools import product
import json
from pathlib import Path
import re
import runpy
import sys

PARITY = Path(__file__).resolve().parents[1]/"lexer-parity"
sys.path.insert(0, str(PARITY))
parity = runpy.run_path(str(PARITY/"run.py"))
stock, verify = parity["stock"], parity["verify"]
check = stock.check
JUMP, PATTERN_PLACE, VARIANT, LITERAL, RANGE = 4, 27, 28, 29, 30
PRIMITIVES = {1:"Add", 2:"Sub", 3:"Mul", 4:"Eq", 5:"Ne", 6:"Le", 7:"Gt"}


class SideEntry(ValueError):
    pass


class SuccessorMismatch(ValueError):
    pass


def constructors(text):
    # Ordering has explicit values. Its second variant uses tag 0.
    equal, = set(re.findall(r"DefId\(2:(\d+) ~ core\[\w+\]::cmp::Ordering::Equal::\{constructor#0}\)", text))
    names = {int(k):name for k,name in re.findall(
        r"DefId\(0:(\d+) ~ rustc_lexer\[\w+\]::(?:unescape::)?((?:TokenKind|EscapeError)::\w+)::\{constructor#0}\)", text)}
    result = {int(k):name for k,name in re.findall(
        r"DefId\(2:(\d+) ~ core\[\w+\]::result::Result::(Ok|Err)::\{constructor#0}\)", text)}
    check(names and len(result) == 2, "missing constructors")
    ranges = {}
    for line in text.splitlines():
        if line.lstrip().startswith("span: "):
            position = stock.span(line)
        if "Range ( PatRange" in line:
            bounds = re.findall(r"Finite\(Leaf\((0x\w+)\)\)", line)
            check(position and len(bounds) == 2 and "end: Included, ty: char" in line, line)
            ranges[position] = tuple(int(b,16) for b in bounds)
    return int(equal), names, result, ranges


class Decisions:
    def __init__(self, q, code, ref, variants, phase, blocks, tags):
        self.equal, self.names, self.result, self.ranges = tags
        self.q, self.code, self.ref, self.phase, self.blocks = q, code, ref, phase, blocks
        self.boolean = {}
        self.pattern = {}
        self.switch = {}
        self.values = defaultdict(lambda: defaultdict(set))
        self.stock_edges = defaultdict(set)
        self.native_edges = defaultdict(set)
        self.calls = {bb:r["sites"][0] for bb,r in ref[phase]["calls"].items()}
        self.decisions = ref[phase]["switches"]
        for pc, op in code.items():
            if op.op == verify.BRANCH:
                if self.tag(op.a) != "Let":
                    self.boolean_site(pc, op.a)
            elif op.op in (VARIANT, LITERAL, RANGE):
                self.pattern_site(pc, op, variants)
        for row in self.decisions:
            block = blocks[row["bb"]]
            check(row["cases"] == block["cases"] and
                  block["code"][-1].count(": bb") == len(row["cases"]), ("switch labels", row))
            if row["bb"] not in self.boolean:
                self.stock_site(row)

    def tag(self, site):
        return self.q.text(self.q.nodes[site][7])

    def boolean_site(self, pc, condition):
        # If MIR branches before materializing the expression, the final
        # operand of a lazy expression supplies the enclosing branch value.
        site, inverted = condition, False
        while True:
            span = self.ref["spans"].get(site)
            options = [r["bb"] for r in self.decisions if r["span"] == span and
                       set(r["cases"]) == {"0", "otherwise"} and
                       not any("discriminant(" in s for s in self.blocks[r["bb"]]["code"])]
            if len(options) == 1:
                bb, = options
                check(bb not in self.boolean, ("duplicate boolean switch", bb))
                self.boolean[bb] = (pc, site, inverted)
                return
            name = self.q.text(self.q.nodes[site][8])
            if self.tag(site) == "Unary" and name == "Not":
                inverted = not inverted
            else:
                check(self.tag(site) == "Binary" and name in ("And", "Or"),
                      ("unpaired boolean", self.ref["path"], condition, span))
            site = self.q.children(site)[-1]

    def pattern_site(self, pc, op, variants):
        # Follow PatternPlace through Or, tuple/variant fields and borrows to
        # the actual HIR scrutinee. Distinguish fields of the same tuple.
        root, path = op.site, []
        while self.code[verify.entry(root)].op == PATTERN_PLACE:
            src = self.code[verify.entry(root)]
            if src.b != verify.NONE:
                path.append(src.b)
            root = src.a
        path = tuple(reversed(path))
        lo = hi = op.b
        if op.op == VARIANT:
            # Ordering::Equal is explicitly zero in core, at ordinal one.
            key = op.crate, op.target
            lo = hi = 0 if key == (2,self.equal) else variants[key]
        elif op.op == RANGE:
            check(op.flags == 1 and op.b <= op.extra, ("unsupported range", op))
            hi = op.extra
        self.pattern[pc] = (root, path, lo, hi)
        # One representative per interval on which every predicate is
        # constant. Include the complement even for exhaustive enum tests.
        self.values[root][path].update((0 if op.op != VARIANT else -1, lo, hi+1))

    def source(self, root):
        parent = self.q.nodes[root][2]
        outer = self.ref["spans"][parent]
        if self.tag(parent) == "Let":
            # "while let P = e" uses the span of P. The fixture has only
            # single-line ASCII let patterns, offsets relative to "let".
            pat = self.q.children(parent)[0]
            filename, line, col, end, _ = outer.rsplit(":", 4)
            check(line == end.strip(), ("multiline let", outer))
            start = int(col) - self.q.nodes[parent][3]
            a, b = self.q.nodes[pat][3:5]
            return f"{filename}:{line}:{start+a}: {line}:{start+b}"
        check(self.tag(parent) == "Match", ("scrutinee parent", root))
        return outer.rsplit(": ",1)[0]+": "+self.ref["spans"][root].rsplit(": ",1)[1]

    def stock_site(self, row):
        bb = row["bb"]
        code = self.blocks[bb]["code"]
        test = code[-1].partition("switchInt(")[2].partition(") ->")[0]
        discr = [s for s in code if " = discriminant(" in s]
        if discr:
            expression, = discr
            lhs, place = expression.split(" = discriminant(")
            check(test == "move " + lhs, (bb, expression, test))
            for statement in code:
                if " = deref_copy " in statement:
                    temp, src = statement.split(" = deref_copy ")
                    if "(*"+temp+")" in place:
                        place = src
            kind = VARIANT
        elif test.startswith("copy "):
            kind, place = LITERAL, test
        else:
            expr = code[-2]
            part = re.fullmatch(r"(_\d+) = Le\((.*), (.*)\);",expr)
            check(part and test == "move "+part[1], ("unrecognized switch",bb,code[-2:]))
            left = part[2].startswith("const ")
            bound, place = (part[2],part[3]) if left else (part[3],part[2])
            bound = ord(re.fullmatch(r"const '(.)'",bound)[1])
            kind = RANGE
        path = tuple(map(int,re.findall(r"\.(\d+)",place)))
        labels = {int(k) for k in row["cases"] if k != "otherwise"}
        hits = defaultdict(set)
        for pc,(root,field,lo,hi) in self.pattern.items():
            if field != path or self.code[pc].op != kind:
                continue
            if kind == RANGE:
                if (lo if left else hi) != bound or self.ranges.get(row["span"]) != (lo,hi):
                    continue
                parent = self.q.nodes[root][2]
                # The range must be inside this particular enclosing match.
                start, end = self.ref["spans"][parent].rsplit(": ",1)
                line = int(row["span"].rsplit(":",4)[1])
                if not int(start.rsplit(":",2)[1]) <= line <= int(end.split(":")[0]):
                    continue
            elif self.source(root) != row["span"] or lo not in labels:
                continue
            hits[root].add(lo)
        check(len(hits)==1, ("pattern condition",self.ref["path"],bb,row["span"],path,hits))
        root, = hits
        if kind != RANGE:
            check(hits[root] == labels, ("case keys",bb,hits,labels))
        self.switch[bb] = (root,path,("min" if left else "max") if kind==RANGE else "cases",
                           bound if kind==RANGE else None)

    def mir_next(self, bb, root=None, values=None, *, steps):
        seen = set()
        while bb not in seen:
            seen.add(bb)
            block = self.blocks[bb]
            # A resumed match starts at the terminator. The statements
            # leading to it were accounted for on the incoming segment.
            statements = () if root is not None and len(seen) == 1 else block["code"]
            for stmt in statements:
                token = re.fullmatch(r"_\d+ = ((?:TokenKind|EscapeError)::\w+);", stmt)
                result = re.match(r"_\d+ = Result::<.*>::(Ok|Err)\(", stmt)
                primitive = re.match(r"_\d+ = (Add|Sub|Mul|Eq|Ne|Le|Gt)\(", stmt)
                # The two Le comparisons inside a range are represented
                # by a single native TestRange, checked by partitioning.
                if primitive and primitive[1] == "Le" and bb in self.switch and self.switch[bb][2] in ("min","max"):
                    primitive = None
                if token or result or primitive:
                    steps.append(("value", (token or result or primitive)[1]))
                if root is not None:
                    steps.extend(("value", v) for v in re.findall(r"const (true|false)\b", stmt))
            if bb in self.calls:
                return ("call",self.calls[bb]), bb
            if bb in self.boolean:
                return ("bool",self.boolean[bb][0]), bb
            if bb in self.switch:
                site, path, kind, bound = self.switch[bb]
                if root != site:
                    return ("match",site), bb
                v = values[path]
                key = str(v) if kind == "cases" else str(int(v >= bound if kind=="min" else v <= bound))
                if key not in block["cases"]:
                    key = "otherwise"
                self.stock_edges[bb].add(key)
                steps.append((bb,key))
                bb = block["cases"][key]
            elif block["kind"] in ("return", "unreachable"):
                return (block["kind"],), bb
            else:
                bb, = block["normal"]
        raise ValueError(("MIR jump cycle", bb))

    def native_next(self, pc, root=None, values=None, *, steps):
        seen, failed = set(), set()
        while pc not in seen:
            seen.add(pc)
            x = self.code[pc]
            if x.op == 9 and not x.crate and x.target in self.names:
                steps.append(("value", self.names[x.target]))
            if x.op == 16 and x.crate == 2 and x.target in self.result:
                steps.append(("value", self.result[x.target]))
            if x.op in (20,23):
                steps.append(("value", PRIMITIVES[x.extra]))
            if root is not None and x.op == 8 and x.extra == 1 and self.tag(x.site) == "Lit":
                steps.append(("value", str(bool(x.a)).lower()))
            if x.op == verify.CALL:
                return ("call",x.site), pc
            if x.op in (verify.RETURN,6):
                return ("return" if x.op == verify.RETURN else "unreachable",), pc
            if pc in self.pattern:
                site,path,lo,hi = self.pattern[pc]
                if root != site:
                    return ("match",site), pc
                take = lo <= values[path] <= hi
            elif x.op == verify.BRANCH:
                if self.tag(x.a) != "Let":
                    return ("bool",pc), pc
                # The native Let node starts true and explicitly writes
                # false at its miss PC before the enclosing If reads it.
                take = x.a not in failed
            else:
                if x.op == 8 and self.tag(x.site) == "Let" and x.a == 0:
                    failed.add(x.site)
                pc = x.next
                continue
            self.native_edges[pc].add(take)
            steps.append((pc,take))
            pc = x.next if take else x.other
        raise ValueError(("LIR jump cycle", pc))

    def compare(self, entry):
        self.native_edges.clear()
        self.stock_edges.clear()
        self.paths = []
        todo = [(0,entry)]
        by_site = {op.site:op for op in self.code.values() if op.op == verify.CALL}
        for bb,site in self.calls.items():
            if not self.ref["calls"][site]["diverges"]:
                dest, = self.blocks[bb]["normal"]
                todo.append((dest,by_site[site].next))
        for bb,(pc,_,inverted) in self.boolean.items():
            for key, dest in self.blocks[bb]["cases"].items():
                taken = (key == "otherwise") != inverted
                self.stock_edges[bb].add(key)
                self.native_edges[pc].add(taken)
                todo.append((dest,self.code[pc].next if taken else self.code[pc].other))
        seen = set()
        while todo:
            bb, pc = todo.pop()
            if (bb,pc) in seen:
                continue
            seen.add((bb,pc))
            left, right = [], []
            a, s = self.mir_next(bb, steps=left)
            b, t = self.native_next(pc, steps=right)
            if a != b or left != right:
                raise SuccessorMismatch(("successor", self.ref["path"], bb,pc,a,b,left,right))
            if a[0] != "match":
                continue
            root = a[1]
            fields = self.values[root]
            for point in product(*map(sorted,fields.values())):
                domain = dict(zip(fields,point,strict=True))
                left, right = [], []
                a, u = self.mir_next(s,root,domain,steps=left)
                b, v = self.native_next(t,root,domain,steps=right)
                outputs = [e for k,e in left if k == "value"]
                if a != b or outputs != [e for k,e in right if k == "value"]:
                    raise SuccessorMismatch(("case",self.ref["path"],s,t,domain,a,b,left,right))
                self.paths.append(dict(root=root, inputs=list(domain.items()), stock=left, native=right, exit=a))
                if a[0] == "match":
                    todo.append((u,v))

    @staticmethod
    def miss_path(q, code, entry, first, pc, root, literal):
        """Check both reads and prove the first miss is the only route to the second."""
        # In reverse, demand exactly one incoming edge, including unwind and
        # function entry. Stop at the instruction defining the first projection
        # from the scrutinee. A call, other write, cycle or side entry fails.
        def predecessors():
            incoming = defaultdict(list)
            incoming[entry].append((None, "entry"))
            for src, op in code.items():
                for kind in ("next", "other", "unwind"):
                    incoming[getattr(op,kind)].append((src,kind))
            return incoming

        def unique(pc):
            edges = incoming[pc]
            if len(edges) != 1:
                raise SideEntry(pc, edges)
            return edges[0]

        def projection(test):
            op = code[test]
            token, = q.children(op.site)
            check(op.op == LITERAL and op.a == op.site and (op.flags,op.b,op.extra)
                  == q.operands[token][2:5] == (2,literal,0), ("literal", test))
            site, field = op.site, None
            chain = [test]
            while site != root:
                src, edge = unique(chain[-1])
                check(edge == "next" and src not in chain, ("projection path", test, src, edge))
                chain.append(src)
                x = code[src]
                if x.op == JUMP:
                    continue
                check(x.op == PATTERN_PLACE and x.site == x.dst == site and x.extra == 0,
                      ("non-projection", test, src))
                if x.b != verify.NONE:
                    check(field is None and x.b == 0 and q.text(q.typed[site][0]) == "char",
                          ("tuple field", site))
                    field = x.b
                check(field == 0 and q.text(q.typed[x.a][0]) == "(char, char)",
                      ("tuple source", x.a))
                site = x.a
            return list(reversed(chain))

        incoming = predecessors()
        earlier = projection(first)
        later = projection(pc)
        # The sole intervening instruction is the arm entry jump.
        arm = code[first].other
        check(unique(later[0]) == (arm,"next") and code[arm].op == JUMP and
              unique(arm) == (first,"other"), ("arm predecessors", arm))
        check(root not in {code[i].dst for i in earlier+later if code[i].op == PATTERN_PLACE},
              ("tuple overwritten", root))
        return earlier, arm, later

    def guard_path(self, first, arm, pc):
        q, code = self.q, self.code
        root, path, literal, _ = self.pattern[pc]
        # Independently follow the hash case through its guard in stock and
        # native. Failure must bypass the second test to the wild arm's body.
        dispatch, = [bb for bb,s in self.switch.items() if s == (root,path,"cases",None)]

        def paired(bb, target):
            left, right = [], []
            a, b = self.mir_next(bb, steps=left)
            c, t = self.native_next(target, steps=right)
            check(a == c and left == right, ("guard path", a, c, left, right))
            return a, b, t

        event, call_bb, call = paired(self.blocks[dispatch]["cases"][str(literal)], code[first].next)
        check(event[0] == "call", ("guard call", event))
        continuation, = self.blocks[call_bb]["normal"]
        test, guard_bb, guard = paired(continuation, code[call].next)
        branch = code[guard]
        check(test == ("bool",guard) and self.boolean[guard_bb] == (guard,event[1],False)
              and branch.a == event[1], ("guard branch", test, guard_bb))
        verify.check_branch(q, branch)
        alternatives, body = q.children(code[arm].site)
        check(self.tag(alternatives) == "Or" and branch.other == verify.entry(body),
              ("guard fallback", guard, arm))
        dest = code[pc].next
        tail = []
        while dest != branch.other:
            x = code[dest]
            check(dest not in tail and (x.op == JUMP or (x.op == PATTERN_PLACE and
                  self.tag(x.site) == "Wild")), ("fallback path", dest))
            tail.append(dest)
            dest = x.next
        fallback, _, _ = paired(self.blocks[guard_bb]["cases"]["0"], branch.other)
        return dict(stock_dispatch=dispatch,stock_guard=guard_bb,guard=guard,
                    fallback=branch.other,exit=fallback,after_hit=tail)

    def repeated_literal(self, entry, pc):
        """Prove the repeated test's true edge impossible in this LIR graph."""
        q, code = self.q, self.code
        root, path, literal, hi = self.pattern[pc]
        check(literal == hi == ord("#") and path == (0,) and self.tag(root) == "Tup" and
              q.text(q.typed[root][0]) == "(char, char)", ("expected char tuple", root, path))

        first, = [t for t, key in self.pattern.items() if t != pc and key == self.pattern[pc]]
        earlier, arm, later = self.miss_path(q,code,entry,first,pc,root,literal)
        proof = self.guard_path(first,arm,pc)
        guard = proof["guard"]
        # Redirecting guard failure to the arm entry would also reach this
        # body for '#', but would permit the formerly impossible true edge.
        changed = dict(code)
        changed[guard] = code[guard]._replace(other=arm)
        try:
            self.miss_path(q,changed,entry,first,pc,root,literal)
        except SideEntry as exc:
            site, incoming = exc.args
            check(site == arm and set(incoming) == {(guard,"other"),(first,"other")},
                  ("unexpected bypass", site, incoming))
        else:
            raise ValueError(("guard redirect escaped detection", guard, pc))
        return dict(root=root,field=path,literal=literal,infeasible_outcome=True,
                    earlier=earlier,after_miss=[arm]+later,guard_redirect_rejected=True,**proof)

    def report(self, entry):
        self.compare(entry)
        stock_rows = {}
        for row in self.decisions:
            bb = row["bb"]
            if bb in self.boolean:
                pc, site, inverted = self.boolean[bb]
                condition = dict(kind="boolean",pc=pc,operand=site,inverted=inverted)
            else:
                site,path,kind,bound = self.switch[bb]
                condition = dict(kind=kind,root=site,field=path,bound=bound)
            stock_rows[bb] = dict(condition=condition, span=row["span"], targets=row["cases"],
                                  unpaired=sorted(row["cases"].keys()-self.stock_edges[bb]))
        native_rows = {}
        for pc,x in self.code.items():
            if x.op in (verify.BRANCH,VARIANT,LITERAL,RANGE):
                native_rows[pc] = dict(site=x.site,op=x.op,targets=[x.other,x.next],
                                       unpaired=sorted({False,True}-self.native_edges[pc]))
        for pc, row in native_rows.items():
            if row["op"] == LITERAL and row["unpaired"] == [True]:
                row["proof"] = self.repeated_literal(entry, pc)
        paths = self.paths
        # Replay each decision with its first explicit label and otherwise
        # exchanged. A shared destination or an unobserved data difference
        # may be indistinguishable, which is a limit of this comparison.
        for bb, row in stock_rows.items():
            cases = self.blocks[bb]["cases"]
            key = next(k for k in cases if k != "otherwise")
            cases[key], cases["otherwise"] = cases["otherwise"], cases[key]
            try:
                self.compare(entry)
                detected = False
            except SuccessorMismatch:
                detected = True
            finally:
                cases[key], cases["otherwise"] = cases["otherwise"], cases[key]
            row["swap"] = dict(label=key, detected=detected)
        return dict(path=self.ref["path"], stock=stock_rows, native=native_rows, pattern_paths=paths)


def summary(rows, baseline, lir):
    left = [x for owner in rows.values() for x in owner["stock"].values()]
    right = [x for owner in rows.values() for x in owner["native"].values()]
    kinds = Counter(r["condition"]["kind"] for r in left)
    check(len(left) == baseline["counts"]["switch"] and len(right) == lir["branches"] + lir["pattern_tests"],
          "decision count")
    check(all(r["swap"]["detected"] for r in left), "swapped successor escaped detection")
    check(not any(r["unpaired"] for r in left), "missed stock outcomes")
    missed = [(owner["path"],r["op"],r["unpaired"]) for owner in rows.values()
              for r in owner["native"].values() if r["unpaired"]]
    check(missed == [("{impl#1}::advance_token", LITERAL, [True])], ("changed native coverage", missed))
    proofs = [r["proof"] for r in right if "proof" in r]
    raw_unpaired = sum(len(r["unpaired"]) for r in right)
    check(len(proofs) == raw_unpaired, "unproved missed outcome")
    return dict(stock_switches=len(left), stock_kinds=kinds,
                previously_unpaired=baseline["switches_without_individual_outcomes"],
                stock_unpaired=sum(bool(r["unpaired"]) for r in left),
                stock_outcomes=sum(len(r["targets"]) for r in left),
                stock_unpaired_outcomes=sum(len(r["unpaired"]) for r in left),
                native_decisions=len(right), native_unpaired=sum(bool(r["unpaired"]) for r in right),
                native_outcomes=2*len(right),
                native_unpaired_outcomes=raw_unpaired,
                native_proven_infeasible_outcomes=len(proofs),
                native_normalized_outcomes=2*len(right)-len(proofs),
                native_normalized_unpaired_outcomes=raw_unpaired-len(proofs),
                guard_redirects_rejected=sum(r["guard_redirect_rejected"] for r in proofs),
                pattern_paths=sum(len(r["pattern_paths"]) for r in rows.values()),
                swaps_detected=sum(r["swap"]["detected"] for r in left),
                swaps_indistinguishable=sum(not r["swap"]["detected"] for r in left))


def run(module, resolved=Path("runs/lexer-resolved-p5dqrs5g")):
    p = Path(module)/"original/lexer"
    q = parity["Image"](p/"QIN5.qin")
    lir = verify.Module(p/"typed.lir")
    refs = stock.collect(p,q)
    variants = stock.variants(p)
    tags = constructors((p/"stock-thir.out").read_text())
    controls = [parity["read"](Path(d)/"results.json")["original"] for d in (module,resolved)]
    r = Path(resolved)/"original/lexer"
    baseline = parity["mir"](p,r,controls,q,lir,refs)
    inferred = parity["driver"]["infer"].infer_check.compare(r,parity["read"](r/"facts-gpu.out"),refs)
    check(inferred == controls[1]["compare-gpu"], "resolved comparison")
    report = dict(summary={}, owners={}, inferred=inferred,
                  limits=["Control flow uses the native compiler's LIR, prior to AArch64 selection.",
                          "Decision partitions include impossible discriminants and ignore input correlations.",
                          "Calls, returns, other conditions and selected literals are observable checkpoints.",
                          "Unobserved writes or values can differ even when paths agree."])
    bodies = defaultdict(dict)
    for pc, op in enumerate(lir.ops):
        if op.op:
            bodies[op.body][pc] = op
    for phase in verify.PHASES:
        rows = report["owners"][phase] = {}
        for f in lir.functions:
            ref = refs[f.owner]
            if phase not in ref:
                continue
            path = p/"dump"/("rustc_lexer."+ref["path"].replace("::","-")+"."+phase+".after.mir")
            model = Decisions(q,bodies[f.owner],ref,variants,phase,stock.read_mir(path),tags)
            rows[f.owner] = model.report(f.entry)
        report["summary"][phase] = summary(rows,baseline["phases"][phase],baseline["lir"])
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--module",type=Path,default=Path("runs/lexer-module-3fqri36w"))
    cli.add_argument("--resolved",type=Path,default=Path("runs/lexer-resolved-p5dqrs5g"))
    cli.add_argument("--out",type=Path)
    args = cli.parse_args()
    result = run(args.module,args.resolved)
    if args.out:
        args.out.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result["summary"],indent=2))
