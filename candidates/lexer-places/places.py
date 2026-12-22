"""Independent structural checks for local bindings, projections and event identity."""

from collections import Counter, defaultdict
import re
from inputs import require
from origins import short
from events import active


def locals_map(f, proof):
    dump = f.d / "nll" / ("rustc_lexer." + f.name + ".-------.nll.0.mir")
    debug = defaultdict(list)
    for line in dump.read_text().splitlines():
        m = re.match(r"^ +debug (\w+) => (_\d+);", line)
        if m:
            debug[m[1], short(line)].append(m[2])
    by = {}
    guard = {}
    for k, l in f.ls.items():
        if l.cause == 3:
            guard[l.binding] = f.code[f.issued[proof[k][0]]].split(" = ")[0]
    for pc, e in f.es.items():
        if e.x.op != 26:
            continue
        site = e.binding
        name = f.q.text(f.q.nodes[site][8])
        span = f.span(site)
        if f.q.children(site):
            # @ subpatterns are included in HIR. The debug span is only
            # the binding identifier, so require that exact source prefix.
            source, line, col = span.split(":")[:3]
            text = (
                (f.d / "src" / source)
                .read_text()
                .splitlines()[int(line) - 1][int(col) - 1 :]
            )
            require(text.startswith(name + " @ "), text)
            span = f"{source}:{line}:{col}: {line}:{int(col) + len(name)}"
        regs = debug[name, span]
        if site in guard:
            require(guard[site] in regs, site)
            regs = [r for r in regs if r != guard[site]]
        require(len(regs) == 1, (name, span, regs))
        require(by.setdefault(site, regs[0]) == regs[0], site)
    require(len(set(by.values())) == len(by), f.name)
    storage = defaultdict(list)
    for pt, s in f.code.items():
        m = re.fullmatch(r"Storage(Live|Dead)\((_\d+)\);", s)
        if m:
            storage[m[2]].append((pt, m[1]))
    for reg, actions in storage.items():
        require(any(kind == "Live" for _, kind in actions), (reg, actions))
    return dict(bindings=by, guard=guard, storage=storage)


def paths(f):
    fields = dict(f.q.fields)
    checks = Counter()
    for pc, e in f.es.items():
        for step in e.path:
            if step.kind == 1:
                site = step.site
                parent = f.q.nodes[site][2]
                tag = f.q.text(f.q.nodes[parent][7])
                if site in fields:
                    index = fields[site]
                elif parent in fields:
                    index = fields[parent]
                else:
                    require(tag in ("Tuple", "TupleStruct"), (f.name, step, tag))
                    index = f.q.children(parent).index(site)
                require(index == step.index, ("field mismatch", step, index))
            elif step.kind == 2:
                require(step.index in (0, 1), step)
                if not step.index:
                    require(f.q.text(f.q.nodes[step.site][8]) == "Deref", step)
            elif step.kind == 3:
                test = f.es[3 * step.site + 2].x
                require(
                    test.op == 28
                    and (test.target, test.crate) == (step.index, step.aux),
                    step,
                )
            elif step.kind == 4:
                (match,) = [r for r in f.q.captures if r[:2] == (step.aux, step.index)]
                require(match[2] == e.base and step.aux == e.x.body, step)
            elif step.kind == 5:
                require(step.index in f.q.children(step.site), step)
            else:
                raise ValueError(step)
            checks[step.kind] += 1
        if e.x.op == 13:
            require(
                e.path
                and e.path[-1].kind == 1
                and e.path[-1].index == fields[e.x.site],
                e,
            )
        if e.x.op == 18:
            require(e.path and e.path[0].kind == 4 and e.path[0].index == e.x.b, e)
        if e.x.op in (22, 23, 26):
            require(e.flags & 8, e)
        if e.x.op == 31:
            require(e.flags & 256, e)
    return checks


def stock_place(text):
    """Parse only the nested local, deref and field grammar of the loan RHS."""
    if re.fullmatch(r"_\d+", text):
        return text, []
    if text.startswith("(*") and text.endswith(")"):
        reg, path = stock_place(text[2:-1])
        return reg, [*path, "*"]
    field = re.fullmatch(r"\((.+)\.(\d+): [^()]+\)", text)
    require(field is not None, ("unsupported stock projection", text))
    reg, path = stock_place(field[1])
    return reg, [*path, int(field[2])]


def operand(source, e, bindings):
    reg, path = stock_place(
        source.removeprefix("&").removeprefix("mut ").removesuffix(";")
    )
    if e.kind == 1:
        require(reg == bindings[e.base], (source, e, bindings[e.base]))
    # A captured local is addressed through the closure's self reference.
    # The native capture index includes that first receiver dereference.
    steps = []
    if e.kind == 4:
        require(reg == "_1" and e.path[0].kind == 4, e)
        steps.append("*")
    for step in e.path:
        require(step.kind in (1, 2, 4), step)
        steps.append("*" if step.kind == 2 else step.index)
    require(steps == path, ("ordered projection mismatch", source, e))


def validate(f, proof):
    # Bind each concrete operand to its stock local or guard field.
    result = locals_map(f, proof)
    result["steps"] = paths(f)
    for k, l in f.ls.items():
        i, _ = proof[k]
        source = f.code[f.issued[i]].split(" = ")[1]
        e = f.es[l.pc]
        require(k in active(f.es[l.start], f.ls), l)
        if l.cause >= 2:
            index = re.findall(r"\.(\d+): ", source)
            require(
                index == ([] if not l.flags >> 16 else [str((l.flags >> 16) - 1)]),
                ("guard field", source, l),
            )
            require(
                l.guard == e.guard and l.last == l.pc and l.start == 3 * e.test + 1, l
            )
        if l.cause == 1:
            (cap,) = [r for r in f.q.captures if r[:2] == (e.x.target, l.slot)]
            require(cap[2:4] == (l.base, l.mode), l)
        if l.cause == 0:
            operand(source, e, result["bindings"])
    return result
