"""Decode completed LIR and compare observable edges to independent stock dumps."""
from collections import Counter, defaultdict, namedtuple
import struct
from stock import check, frontier

Function = namedtuple("Function", "owner root entry ret cleanup error at lanes")
Op = namedtuple("Op", "op body site dst ty a b extra crate target next other unwind flags first count")
CALL, BRANCH, RETURN, RESUME = 1, 2, 3, 5
NONE = 2**32 - 1
PHASES = ("built", "ElaborateDrops")


class Module:
    def __init__(self, path):
        data = path.read_bytes()
        magic, nf, self.nodes, nc = struct.unpack_from("<4s3I", data)
        check(magic == b"LIR1" and len(data) == 16 + 48*nf + 64*nc, (magic, nf, nc, len(data)))
        offset = 16 + 32*nf
        self.payload = data[:-16*nf]
        self.functions = [Function(*r) for r in struct.iter_unpack("<8I", data[16:offset])]
        self.ops = [Op(*r) for r in struct.iter_unpack("<16I", self.payload[offset:])]
        self.times = list(struct.iter_unpack("<QQ", data[-16*nf:]))


def occupancy(module):
    events = []
    for begin, end in module.times:
        check(end > begin, (begin, end))
        events.extend([(begin, 1), (end, -1)])
    prev, live, widths = 0, 0, Counter()
    for at, diff in sorted(events):
        if live and at > prev:
            widths[live] += at-prev
        prev, live = at, live+diff
    return dict(widths_ns=widths, peak=max(widths), max_lanes=max(f.lanes for f in module.functions))


def entry(i):
    return 3*i+1


def guard_failure(q, arm):
    """Use known, immutable char patterns to constrain later arms."""
    def pattern(j):
        tag = q.text(q.nodes[j][7])
        args = q.children(j)
        if tag == "Expr":
            token, = args
            if q.operands[token][2] == 2:
                return {q.operands[token][3]}
            target = q.nodes[token][11:13]
            for b in q.bodies:
                if target == (0, b[0]) and q.text(b[-1]) == "Const" and q.operands[b[4]][2] == 2:
                    return {q.operands[b[4]][3]}
        if tag == "Or":
            parts = [pattern(k) for k in args]
            if all(parts):
                return set.union(*parts)
        return set()

    arms = q.children(q.nodes[arm][2])
    pat = q.children(arm)[0]
    known = pattern(pat)
    for candidate in arms[arms.index(arm)+1:]:
        test, *rest = q.children(candidate)
        options = pattern(test)
        if options and known and known.isdisjoint(options):
            continue
        if q.text(q.nodes[pat][7]) == "Tuple" and len(rest) == 1 and q.text(q.nodes[test][7]) == "Or":
            first = pattern(q.children(pat)[0])
            for choice in q.children(test):
                left, right = q.children(choice)
                if first and first <= pattern(left) and q.text(q.nodes[right][7]) == "Wild":
                    return entry(rest[0])
        return entry(candidate)
    raise ValueError(f"unmatched guard {arm}")


def shortcut(q, site, value):
    """Evaluate the enclosing source condition after short-circuiting one operand."""
    initial = value
    j = site
    while True:
        parent = q.nodes[j][2]
        n = q.nodes[parent]
        args = q.children(parent)
        kind, tag, name = (q.text(k) for k in n[6:9])
        if tag == "Unary" and name == "Not":
            value = not value
        elif tag == "Binary" and name in ("And", "Or"):
            if j == args[0] and value == (name == "And"):
                return entry(args[1])
        elif tag == "If" and j == args[0]:
            if not value and len(args) == 2:
                return entry(parent) + 2
            return entry(args[1 if value else 2])
        elif kind == "Arm" and len(args) == 3 and j == args[1]:
            return entry(args[2]) if value else guard_failure(q, parent)
        else:
            return entry(j if value == initial else site) + 2
        j = parent


def check_branch(q, op):
    n = q.nodes[op.site]
    kind = q.text(n[6])
    tag = q.text(n[7])
    args = q.children(op.site)
    done = entry(op.site)+2
    if kind == "Arm":
        yes = entry(args[2])
        no = guard_failure(q, op.site)
        condition = args[1]
    elif tag == "If":
        condition, yes = args[0], entry(args[1])
        no = entry(args[2]) if len(args) == 3 else done
    elif tag == "Binary" and q.text(n[8]) in ("And", "Or"):
        condition, yes = args[0], entry(args[1])
        no = shortcut(q, op.site, q.text(n[8]) == "Or")
        if q.text(n[8]) == "Or":
            yes, no = no, yes
    else:
        raise ValueError(f"unrecognized branch {op.site} {kind} {tag}")
    check(op.a == condition and op.next == yes and op.other == no,
          ("wrong branch", op.site, op.a, op.next, op.other, condition, yes, no))


def check_call(q, op, ref, f):
    site = op.site
    target = ref["calls"].get(site)
    check(target and (op.crate, op.target) == target["target"], ("wrong call", site, target))
    check(op.unwind == f.cleanup, ("wrong cleanup", site, op.unwind, f.cleanup))
    n = q.nodes[site]
    args = q.children(site)
    if q.text(n[7]) == "MethodCall" or (q.text(n[7]) == "Call" and not q.typed[site][5]):
        args = args[1:]
    check(args == q.edges[op.first:op.first+op.count], ("call arguments", site))


def controls(q, bodies, ops):
    """Corrupt one real destination of each kind independently after publication."""
    fs = {f.owner: f for f in bodies}
    call = next(op for op in ops if op.op == CALL and not op.crate)
    other = next(op for op in ops if op.op == CALL and not op.crate and op.target != call.target)
    branch = next(op for op in ops if op.op == BRANCH and q.text(q.nodes[op.site][7]) == "If")
    return fs, call, other, branch


def negative(q, bodies, ops, refs):
    fs, call, other, branch = controls(q, bodies, ops)
    test = next(x for x in ops if x.op == 28 and not x.crate)
    sibling = next(x for x in ops if x.op == 28 and not x.crate
                   and x.b == test.b and x.target != test.target)
    res = {}
    for key, check_op, original, changed in [
        ("call", lambda x: check_call(q, x, refs[x.body], fs[x.body]), call, call._replace(target=other.target)),
        ("cleanup", lambda x: check_call(q, x, refs[x.body], fs[x.body]),
         call, call._replace(unwind=fs[call.body].ret)),
        ("branch", lambda x: check_branch(q, x), branch, branch._replace(other=branch.next)),
        ("identity", lambda x: check_identity(q, x), test, test._replace(target=sibling.target)),
    ]:
        check_op(original)
        try:
            check_op(changed)
        except ValueError as exc:
            check(f"wrong {key}" in str(exc), exc)
            res[key] = dict(site=original.site, before=original, after=changed)
        else:
            raise ValueError(f"undetected {key}")
    for key, opnum, field in [("pattern edge", 28, "other"), ("pattern literal", 29, "b")]:
        pc = next(j for j, op in enumerate(ops) if op.op == opnum)
        op = ops[pc]
        code = {p: ins for p, ins in enumerate(ops) if ins.body == op.body}
        code[pc] = op._replace(**{field: op.next if field == "other" else op.b+1})
        try:
            pattern_tree(q, code, fs[op.body])
        except ValueError as exc:
            check(key in str(exc), exc)
            res[key] = dict(site=op.site, before=op, after=code[pc])
        else:
            raise ValueError(f"undetected {key}")
    return res


def check_identity(q, op):
    site = op.site
    tag = q.text(q.nodes[site][7])
    key = q.children(site)[0] if tag in ("Expr", "Call") else site
    expected = q.nodes[key][11:13]
    if op.op == 28:
        if q.typed[key][5]:
            expected = q.typed[key][4:6]
    elif q.sites[key][0]:
        ty = q.type_row(q.sites[key][0])
        if ty[0] == 12:
            expected = ty[2:4]
    check((op.crate, op.target) == expected, ("wrong identity", site, expected, op.crate, op.target))


def phase_check(graph, f, code, ref, phase):
    """Normalize jump chains. Compare the next possible call/return, including loop edges."""
    truth = ref[phase]
    where = {}
    for row in truth["calls"].values():
        for site in row["sites"]:
            where[site] = row
    anchors = {pc: "call " + str(sorted(where[op.site]["sites"])) if op.site in where else "unexpected"
               for pc, op in code.items() if op.op == CALL}
    anchors.update({pc: "return" for pc, op in code.items() if op.op == RETURN})
    differences = []
    checked = Counter()

    def compare(key, site, starts, expected):
        actual = frontier(graph, starts, anchors)
        checked[key] += 1
        if actual != expected:
            differences.append(dict(kind=key, site=site, expected=expected, actual=actual))

    compare("entry", code[f.entry].site, [f.entry], truth["entry"])
    switches = defaultdict(list)
    for row in truth["switches"]:
        switches[row["span"]].append(row)
    for pc, op in code.items():
        if op.op == CALL and op.site in where:
            row = where[op.site]
            compare("call", op.site, graph[pc], row["successors"])
            if row["cleanup"] not in ("resume", "continue") or code[op.unwind].op != RESUME:
                differences.append(dict(kind="cleanup", site=op.site))
        if op.op == BRANCH:
            options = switches[ref["spans"].get(op.a)]
            if len(options) == 1 and set(options[0]["cases"]) == {"0", "otherwise"}:
                outcomes = options[0]["outcomes"]
                compare("true", op.site, [op.next], outcomes["otherwise"])
                compare("false", op.site, [op.other], outcomes["0"])
    return dict(checked=checked, ambiguous=truth["counts"]["ambiguous"], differences=differences)


def pattern_tree(q, code, f):
    """Check all pattern edges top down, independently of the upward worker walk."""
    constants = {b[0]: q.operands[b[4]][2:] for b in q.bodies if q.text(b[-1]) == "Const"}
    fields = dict(q.fields)
    derefs = Counter(p[0] for p in q.patterns)
    visited = set()

    def walk(site, src, index, yes, no):
        pc = entry(site)
        projection, test, finish = (code[pc+j] for j in range(3))
        check((projection.op, projection.a, projection.b, projection.extra, projection.next)
              == (27, src, index, derefs[site], pc+1), ("pattern place", site))
        check(finish.next == yes and test.a == site, ("pattern continuation", site))
        tag, children = q.text(q.nodes[site][7]), q.children(site)
        target, kind = pc+2, 4
        if tag == "Expr":
            token, = children
            data = q.operands[token][2:]
            if not data[0] and q.nodes[token][10:12] == (1, 0):
                data = constants.get(q.nodes[token][12], data)
            kind = 29 if data[0] else 28
            if kind == 29:
                check((test.flags, test.b, test.extra) == data, ("pattern literal", site))
        elif tag == "Range":
            kind = 30
            check((test.b, test.extra, test.flags) == (q.operands[children[0]][3],
                  q.operands[children[1]][3], q.operands[site][2]), ("pattern range", site))
        elif tag in ("Or", "Struct", "Tuple", "TupleStruct", "Binding"):
            if tag in ("Struct", "TupleStruct"):
                kind = 28
            for j in reversed(range(len(children))):
                child = children[j]
                passed, failed = (pc+2, no if target == pc+2 else target) if tag == "Or" else (target, no)
                if tag == "Struct":
                    field, = q.children(child)
                    check(code[entry(child)].next == entry(field) and code[entry(child)+2].next == passed,
                          ("field continuation", site))
                    walk(field, site, fields[child], entry(child)+2, failed)
                else:
                    walk(child, site, j if tag in ("Tuple", "TupleStruct") else NONE, passed, failed)
                target = entry(child)
        else:
            check(tag == "Wild", (tag, site))
        check((test.op, test.next, test.other) == (kind, target, no if kind != 4 else 0),
              ("pattern edge", site, test, kind, target, no))
        visited.add(site)

    for pc, op in code.items():
        if pc != entry(op.site):
            continue
        n = q.nodes[op.site]
        tag = q.text(n[7])
        args = q.children(op.site)
        if q.text(n[6]) == "Arm":
            arms = q.children(n[2])
            pos = arms.index(op.site)
            failed = entry(arms[pos+1]) if pos+1 < len(arms) else f.cleanup+1
            check(op.next == entry(args[0]), ("arm start", op.site))
            walk(args[0], arms[0], NONE, entry(args[1]), failed)
            join = code[pc+2]
            check((join.op, join.a, join.dst, join.next) == (24, args[-1], n[2], entry(n[2])+1),
                  ("arm result", op.site))
        elif tag == "Let" and len(args) >= 2 and code[entry(args[0])].op == 27:
            walk(args[0], args[1], NONE, pc+2, pc+1)
        elif op.op == 7:
            walk(args[0], op.site, NONE, pc+2, f.cleanup+1)
    check(visited == {op.site for op in code.values() if op.op == 27}, ("pattern coverage", f.owner))
    return len(visited)


def reconcile_places(q, code, ref, phase):
    """Match the remaining named MIR reads folded into place-consuming instructions."""
    if phase not in ref:
        return Counter()
    direct = Counter((ref["spans"].get(x.site), q.text(q.nodes[x.a][8]),
                      "copy" if x.op == 10 else "move")
                     for x in code.values() if x.op in (10, 11))
    candidates = defaultdict(set)
    for pc, op in code.items():
        if op.op == 12:
            parent = q.nodes[op.site][2]
            name = q.text(q.nodes[op.a][8])
            tag = q.text(q.nodes[parent][7])
            consumer = code[entry(parent)+1]
            if tag == "Match" and q.children(parent)[0] == op.site:
                candidates[name, "pattern"].add(op.site)
            if (tag == "AssignOp" and consumer.op == 23 and consumer.a == op.site):
                candidates[name, "update"].add(parent)
            if (consumer.op, consumer.flags, consumer.a) == (15, 10, op.site):
                candidates[name, "deref"].add(op.site)
        if op.op == 17:
            for cap in q.captures[op.first:op.first+op.count]:
                if cap[3] == 4:
                    candidates[q.text(q.nodes[cap[2]][8]), "capture"].add(op.site)
    folded = Counter()
    for pos, name, effect, role in ref[phase]["named"]:
        key = pos, name, effect
        if direct[key]:
            direct[key] -= 1
        else:
            choices = candidates[name, role]
            if role == "update":
                choices = {k for k in choices if ref["spans"].get(k) == pos}
            check(effect == "copy" and len(choices) == 1,
                  ("unresolved named use", ref["path"], phase, key, role))
            folded[role] += 1
    check(not any(direct.values()), ("surplus reads", direct))
    return folded


def values(q, code, ref, variants, phases=PHASES):
    """Check observable source places. Compiler-created storage differs between IRs."""
    counts = Counter()
    fields = dict(q.fields)
    bindings = {r[0]: r[1:] for r in q.bindings}
    for op in code.values():
        site = op.site
        if op.op in (10, 11):  # Copy or move from a named local
            name = q.text(q.nodes[op.a][8])
            check(q.nodes[site][10:13] == (2, 0, op.a), ("local", site))
            kind = "copy" if op.op == 10 else "move"
            for phase in phases:
                uses = [k for pos, var, k in ref[phase]["places"]
                        if (pos, var) == (ref["spans"].get(site), name)]
                check(uses == [kind], (phase, site, name, kind, uses))
            counts[kind] += 1
        if op.op == 13:
            check(op.b == fields[site], ("field", site))
            counts["field"] += 1
        if op.op == 26:
            check((op.dst, op.b, op.extra, op.ty) == bindings[site], ("binding", site))
            counts["bindings"] += 1
        if op.op == 17:
            expected = [r for r in q.captures if r[0] == op.target]
            check(q.nodes[site][9] == op.target and expected == q.captures[op.first:op.first+op.count],
                  ("closure", site))
            counts["closures"] += 1
        if op.op == 18:
            capture, = [c for c in q.captures if c[:2] == (op.body, op.b)]
            check(capture[2:4] == (op.a, op.extra), ("upvar", site))
            counts["upvar_reads"] += 1
        if op.op in (9, 16, 28):
            check_identity(q, op)
            ordinal = op.b if op.op == 28 else op.extra
            if op.target and (op.op != 9 or ordinal != NONE):
                expected = variants[op.crate, op.target]
                check(ordinal in (expected, NONE) and (op.crate or ordinal != NONE or (op.op == 16 and expected == 0)),
                      ("discriminant", site, op.target, ordinal, expected))
                counts["variant_identities"] += 1
            if op.op == 16 and q.text(q.nodes[site][7]) == "Call":
                fn = q.children(site)[0]
                check(q.type_row(q.sites[fn][0])[2:4] == (op.crate, op.target), ("constructor", site))
                counts["constructors"] += 1
        if op.op in (28, 29, 30):
            check(op.next and op.other and op.next != op.other, ("pattern destinations", site))
            counts["pattern_tests"] += 1
    for phase in phases:
        if phase in ref:
            count = ref[phase]["counts"]
            direct = count["unwind_continue"]
            check(not direct or (phase == "ElaborateDrops" and direct == len(ref["calls"])), count)
            cleanup = int(bool(ref["calls"]) and not direct)
            check(not count["drop"] and count["cleanup"] == count["resume"] == cleanup,
                  (phase, ref["path"], count))
    return counts


def compare(module, q, refs, variants):
    check(module.nodes == len(q.nodes) and len(module.functions) == len(q.bodies), "module shape")
    by_body = defaultdict(dict)
    for pc, op in enumerate(module.ops):
        if op.op:
            check(op.body in refs and pc, (pc, op))
            by_body[op.body][pc] = op
    summary = Counter()
    details = {}
    overlap = occupancy(module)
    for f, b in zip(module.functions, q.bodies, strict=True):
        check((f.owner, f.root) == (b[0], b[2]), (b, f))
        ref = refs[f.owner]
        code = by_body[f.owner]
        row = details[f.owner] = dict(function=f._asdict(), path=ref["path"],
                                      counts=Counter(x.op for x in code.values()))
        if f.error:
            summary["refused"] += 1
            if f.at < len(q.nodes):
                n = q.nodes[f.at]
                row["error_at"] = [*n[:2], *n[3:6], q.text(n[6]), q.text(n[7])]
            continue
        summary["lowered"] += 1
        row["values"] = values(q, code, ref, variants)
        row["values"]["pattern_places"] = pattern_tree(q, code, f)
        summary.update(row["values"])
        expressions = [op.site for pc, op in code.items()
                       if pc == entry(op.site) and q.text(q.nodes[op.site][6]) == "Expr"]
        row["expressions"] = len(expressions)
        summary["expressions"] += len(expressions)
        check(code[f.ret].op == RETURN and code[f.cleanup].op == RESUME, f)
        graph, calls, issues = {}, set(), []
        for pc, op in code.items():
            graph[pc] = [t for t in (op.next, op.other) if t]
            check(all(t in code for t in graph[pc]), ("dangling edge", pc, op))
            try:
                if op.op == CALL:
                    check(op.site not in calls, ("duplicate call", op.site))
                    calls.add(op.site)
                    check_call(q, op, ref, f)
                elif op.op == BRANCH:
                    check_branch(q, op)
                    summary["branches"] += 1
            except ValueError as err:
                issues.append(str(err))
        summary["calls"] += len(calls)
        if calls != set(ref["calls"]):
            issues.append(f"call set differs at {sorted(calls ^ set(ref['calls']))}")
        row["issues"] = issues
        summary["issues"] += len(issues)
        for phase in PHASES:
            if phase in ref:
                row[phase] = phase_check(graph, f, code, ref, phase)
                row[phase]["folded_reads"] = reconcile_places(q, code, ref, phase)
                summary[phase + "_differences"] += len(row[phase]["differences"])
                summary[phase + "_compared"] += sum(row[phase]["checked"].values())
    # Include nested closure bodies reached through the callback arguments
    # passed to generic Option and Result operations.
    queue = [k for k, v in refs.items() if v["path"] == "unescape::unescape_char"]
    reached = {}
    while queue:
        owner = queue.pop()
        if owner in reached:
            continue
        code = by_body[owner].values()
        deps = sorted({x.target for x in code if x.op in (CALL, 17) and not x.crate})
        imports = sorted({(x.crate, x.target) for x in code if x.op == CALL and x.crate})
        reached[owner] = dict(path=refs[owner]["path"], dependencies=deps, imports=imports)
        queue.extend(deps)
    check(len(reached) == 9 and sum(details[k]["expressions"] for k in reached) == 347,
          ("unescape_char coverage", reached))
    return dict(summary=summary, overlap=overlap, owners=details, unescape_char=reached,
                controls=negative(q, module.functions, module.ops, refs))
