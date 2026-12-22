"""Project each path between observable instructions to its changing loan states."""

from collections import defaultdict
from origins import live, group, diag
from inputs import require


def walk(start, graph, anchors, states):
    # Keep a concrete witness for each change. Even an unobservable
    # instruction has a location in the resulting state transition.
    paths = defaultdict(set)
    locations = defaultdict(set)
    for src in (None, *anchors):
        name = anchors.get(src, "entry")
        if src in anchors and any(
            anchors.get(p) == name and p != src for p in graph[src]
        ):
            # Only simultaneous capture / guard groups are multi-location.
            require(name.startswith("issue ") and len(graph[src]) == 1, (src, name))
            continue
        initial = frozenset() if src is None else states[src]
        queue = [
            (p, (tuple(sorted(initial)),), ())
            for p in ([start] if src is None else graph[src])
        ]
        while queue:
            p, trail, route = queue.pop()
            require(
                p not in (v for v, _ in route), ("cycle without an observable step", p)
            )
            if p in anchors:
                edge = name, anchors[p]
                # Include the target state. A group can have several stock
                # instructions but no intervening control transfer.
                while (
                    len(graph[p]) == 1
                    and anchors.get(graph[p][0]) == anchors[p]
                    and graph[p][0] != p
                ):
                    require(anchors[p].startswith("issue "), (p, edge))
                    p = graph[p][0]
                value = tuple(sorted(states[p]))
                key = trail if value == trail[-1] else (*trail, value)
                paths[edge].add(key)
                for pos, offset in route:
                    locations[pos].add(((edge, key), offset))
                continue
            value = tuple(sorted(states[p]))
            if value != trail[-1]:
                trail = (*trail, value)
            require(graph[p], ("silent termination", p))
            for n in graph[p]:
                queue.append((n, trail, (*route, (p, len(trail) - 1))))
    return paths, locations


def align(f, sa, na, sg, ng, values, proof):
    # A diverging call's artificial normal successor can never run.
    excluded = []
    for p, site in f.calls.items():
        pc = 3 * site + 2
        e = f.es[pc]
        if not f.edges[p] and e.x.next:
            require(
                f.es[e.x.next].x.op == 6
                and e.x.unwind
                and (not f.ref.get("calls") or f.ref["calls"][site]["diverges"]),
                e,
            )
            ng[pc] = [e.x.unwind]
            excluded.append((pc, e.x.next))
    states = {p: live(after) for p, (_, after) in f.oracle.items()}
    dst = {p: v.copy() for p, v in values.items()}
    for p, label in na.items():
        if label.startswith("issue "):
            dst[p].update(map(int, label[6:].split(",")))
    # A successful guard ends the fake match loan before the binding
    # loan. Model this on the success edge only. The failure edge has no
    # fake reads. Check both numbered locals against MIR before expanding.
    split = []
    for site, keys in group({k: l.pc for k, l in f.ls.items() if l.cause >= 2}).items():
        if len(keys) == 1:
            continue
        (fake,) = [proof[k][0] for k in keys if f.ls[k].cause == 2]
        (binding,) = [proof[k][0] for k in keys if f.ls[k].cause == 3]
        require({fake, binding} <= dst[site] and len(ng[site]) == 2, site)
        a, b = [f.code[f.issued[i]].split(" = ")[0] for i in (fake, binding)]
        (read,) = [
            (bb, j)
            for (bb, j), stmt in f.code.items()
            if stmt == f"FakeRead(ForMatchGuard, {a});"
            and f.code.get((bb, j + 1)) == f"FakeRead(ForGuardBinding, {b});"
        ]
        node = -site
        ng[node] = [ng[site][0]]
        ng[site] = [node, ng[site][1]]
        dst[node] = dst[site] - {fake}
        end = (read[0], read[1] + 1)
        require(end not in sa and node not in na, site)
        sa[end] = na[node] = f"guard success {site}"
        split.append((read, site, fake, binding))
    a, left = walk((0, 0), sg, sa, states)
    b, right = walk(f.b.entry, ng, na, dst)
    require(
        all(len(paths) == 1 for paths in a.values()), ("ambiguous stock paths", f.name)
    )
    common = {(edge, path) for edge in a for path in a[edge] if path in b.get(edge, ())}

    def delta(m):
        return [
            (edge, path)
            for edge in sorted(m)
            for path in sorted(m[edge])
            if (edge, path) not in common
        ]

    # For every instruction in each graph, retain the exact interval on
    # every projected path. Intervals can have multiple predecessors.
    numbered = {item: i for i, item in enumerate(sorted(common))}

    def index(graph, anchors, positions):
        missing = []
        rows = []
        for p in graph:
            if p in anchors:
                rows.append([p, anchors[p]])
            elif positions[p] and all(k in common for k, _ in positions[p]):
                rows.append([p, sorted((numbered[k], j) for k, j in positions[p])])
            else:
                missing.append(p)
        return rows, missing

    stock_rows, sm = index(sg, sa, left)
    native_rows, nm = index(ng, na, right)
    # Reconstruct incoming masks on the stock full CFG, including imaginary
    # edges and cleanup joins, separately from the executable comparison.
    # Materialize the native state at each stock point. No stock masks
    # select the correspondence. On a silent run use the ordinal of the
    # change, not the position or total number of statements.
    projected = {}
    if not sm and not nm and not delta(a) and not delta(b):
        by_label = group(na)
        for label, points in group(sa).items():
            options = {tuple(sorted(dst[k])) for k in by_label[label]}
            require(len(options) == 1, (f.name, label, options))
            (value,) = options
            if label.startswith("issue ") and len(points) > 1:
                # The fake match loan follows the binding. A closure
                # constructs its capture operands in field order.
                (origin,) = by_label[label]
                keys = [k for k, at in f.starts.items() if at == origin]
                keys.sort(key=lambda k: (-f.ls[k].cause, f.ls[k].slot))
                ids = [proof[k][0] for k in keys]
                state = set(value) - set(ids)
                for pos in sorted(points):
                    if pos in f.issued.values():
                        item = ids.pop(0)
                        require(f.issued[item] == pos, (f.name, label, pos))
                        state.add(item)
                    projected[pos] = state.copy()
                require(not ids, label)
            else:
                for pos in points:
                    projected[pos] = set(value)
        for p, entries in left.items():
            masks = {next(iter(b[edge]))[offset] for (edge, _), offset in entries}
            require(len(masks) == 1, (p, masks))
            projected[p] = set(masks.pop())
        require(projected.keys() == f.oracle.keys(), f.name)
    incoming = {p: 0 for p in f.oracle}
    for src, end in diag["fact"](f.d / "facts" / f.name, "cfg_edge"):
        if src.startswith("Mid"):
            point = diag["point"](src)
            if projected:
                incoming[diag["point"](end)] |= sum(1 << j for j in projected[point])
    if projected:
        require(
            all(
                (live(incoming[p]), projected[p]) == (live(u), live(v))
                for p, (u, v) in f.oracle.items()
            ),
            f.name,
        )
    stock_raw = [
        [p, f.code[p], sorted(live(u)), sorted(live(v))]
        for p, (u, v) in f.oracle.items()
    ]
    return dict(
        checked_points=list(projected),
        paired=sorted(common),
        excluded=excluded,
        stock_only=delta(a),
        native_only=delta(b),
        stock_missing=sm,
        native_missing=nm,
        stock_rows=stock_rows,
        native_rows=native_rows,
        split=split,
        stock_raw=stock_raw,
    )
