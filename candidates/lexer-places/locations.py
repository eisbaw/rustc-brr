"""Location accounting on the actual executable edges, excluding imaginary NLL edges."""

from collections import Counter, defaultdict
import re
from inputs import require
from origins import short, live, group, stock
from events import OP


def assignments(f):
    matched = {}
    for pc, e in f.es.items():
        if e.x.op not in (22, 23):
            continue
        name = f.q.text(f.q.nodes[e.base][8])
        places = {k for k, v in f.debug.items() if v == name}
        if e.kind == 1:
            for proj in e.path:
                require(proj.kind == 2, e)
                places = {f"(*{k})" for k in places}
        elif e.kind == 4:
            require(len(e.path) == 1 and e.path[0].kind == 4, e)
            places = {k for k in places if f".{e.path[0].index}:" in k}
        choices = [
            p
            for p, s in f.code.items()
            if s.split(" = ")[0] in places and short(f.lines[p]) == f.span(e.x.site)
        ]
        require(len(choices) == 1, (f.name, e, name, places, choices))
        (pt,) = choices
        if e.x.op == 23:
            require(
                f.code[pt]
                .split(" = ")[1]
                .startswith({1: "Add(", 2: "Sub("}[e.x.extra]),
                (e, f.code[pt]),
            )
        require(pt not in matched, (pt, e))
        matched[pt] = pc
    return matched


def regions(graph, anchors):
    """Partition by preceding and succeeding observations, preserving splits and joins."""
    before = defaultdict(set)
    for p, succ in graph.items():
        for q in succ:
            before[q].add(p)
    front = {}
    for p in graph:
        if p in anchors:
            front[p] = ("anchor", anchors[p])
        else:
            left = stock.frontier(before, [p], anchors)
            right = stock.frontier(graph, [p], anchors)
            front[p] = ("between", tuple(left), tuple(right))
    return front


def analyze(f, proof, values):
    sa = {p: f"call {i}" for p, i in f.calls.items()}
    na = {p: f"call {i}" for p, i in f.sites.items()}
    assigns = assignments(f)
    for pt, pc in assigns.items():
        sa[pt] = na[pc] = f"assign {f.es[pc].x.site}"
    for p, s in f.code.items():
        if s in ("return;", "resume;", "unreachable;"):
            sa[p] = s[:-1]
    for pc, e in f.es.items():
        if e.x.op in (3, 5, 6):
            na[pc] = OP[e.x.op].lower()
    other = set()
    for pc, ks in group(f.starts).items():
        ids = sorted(proof[k][0] for k in ks)
        ps = sorted(f.issued[i] for i in ids)
        require(len({p[0] for p in ps}) == 1, (ps, ks))
        label = "issue " + ",".join(map(str, ids))
        require(pc not in na and all(p not in sa for p in ps), label)
        na[pc] = label
        bb, start = ps[0]
        for j in range(start, ps[-1][1] + 1):
            p = bb, j
            require(p in ps or f.code[p].startswith("StorageLive("), (ps, p))
            sa[p] = label
            if p != ps[-1]:
                other.add(p)
    sgraph = f.edges.copy()
    ngraph = f.native.copy()
    # Keep unwind as a separate transfer, never an ordinary return.
    for p, site in f.calls.items():
        unw = f.blocks[p[0]]["unwind"]
        dest = f.es[3 * site + 2].x.unwind
        require(unw is not None and sa[unw, 0] == na[dest] == "resume", site)
        sgraph[p] = [*sgraph[p], (unw, 0)]
        ngraph[3 * site + 2] = [*ngraph[3 * site + 2], dest]
    s = regions(sgraph, sa)
    n = regions(ngraph, na)
    groups = defaultdict(lambda: dict(stock=[], native=[]))
    for p, k in s.items():
        groups[k]["stock"].append(p)
    for pc, k in n.items():
        groups[k]["native"].append(pc)
    counts = Counter(assignments=len(assigns))
    out = []
    for region, r in groups.items():
        points, pcs = r["stock"], r["native"]
        left = {
            tuple(sorted(live(f.oracle[pt][1]))) for pt in points if pt not in other
        }
        if region[0] == "anchor" and region[1].startswith("issue "):
            new = set(map(int, region[1][6:].split(",")))
        else:
            new = set()
        right = {tuple(sorted(values[pc] | new)) for pc in pcs}
        counts.update(
            stock_grouped=len(points) if pcs else 0,
            native_grouped=len(pcs) if points else 0,
            stock_after_sets=len(points) if pcs and left == right else 0,
            native_after_sets=len(pcs) if points and left == right else 0,
        )
        out.append(
            dict(
                region=region,
                stock=points,
                native=pcs,
                after_stock=sorted(left),
                at_native=sorted(right),
            )
        )
    import trails

    return counts, out, trails.align(f, sa, na, sgraph, ngraph, values, proof)
