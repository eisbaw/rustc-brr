"""Contract observed rustc query dependencies to real per-body provider batches."""

from collections import Counter, defaultdict
from graphlib import TopologicalSorter
import json

from confirm import require, save

ROOTS = {"typeck_root", "mir_borrowck", "mir_built"}


def validate(nodes, edges):
    # Independently check caller->callee edges against immediate activity parents.
    for event, (kind, key, parent, caller) in nodes.items():
        if kind != "Query":
            continue
        while parent != -1 and nodes[parent][0] != "Query":
            parent = nodes[parent][2]
        require(parent == caller, "caller mismatch")
        if parent != -1:
            require(key in edges[nodes[parent][1]], "missing provider edge")


def analyze(folder):
    with (folder / "keys.jsonl").open() as f:
        keys = {k: (name, args) for k, name, args in map(json.loads, f)}
    nodes, providers, roots = {}, {}, {}
    edges = defaultdict(set)
    threads, kinds = Counter(), Counter()
    blocked = 0
    with (folder / "nodes.tsv").open() as file:
        for line in file:
            event, kind, key, tid, start, duration, parent, caller = line.split()
            event, key, parent, caller = map(int, (event, key, parent, caller))
            nodes[event] = kind, key, parent, caller
            kinds[kind] += 1
            if kind == "QueryBlocked":
                blocked += int(duration)
            if kind not in ("Query", "QueryBlocked"):
                continue
            if caller != -1:
                edges[nodes[caller][1]].add(key)
            if kind == "Query":
                threads[tid] += 1
                require(key not in providers, f"duplicate producer {key}")
                providers[key] = event
                name, args = keys[key]
                if name in ROOTS:
                    roots[key] = dict(provider=name, args=args, start_ns=int(start), duration_ns=int(duration),
                                      tid=int(tid), parent=parent, caller=caller)
    validate(nodes, edges)
    for event, (kind, key, _, caller) in nodes.items():
        if kind == "Query" and caller != -1 and keys[key][0] in ROOTS:
            source = nodes[caller][1]
            edges[source].remove(key)
            try:
                validate(nodes, edges)
            except RuntimeError as err:
                require(str(err) == "missing provider edge", err)
                mutation = [source, key]
            else:
                raise RuntimeError("accepted missing provider edge")
            edges[source].add(key)
            break
    else:
        raise RuntimeError("no body dependency to mutate")
    hits = external = outside = 0
    with (folder / "edges.tsv").open() as file:
        for line in file:
            event, target, total = map(int, line.split())
            hits += total
            if target not in providers:
                external += total
            if event == -1 or nodes[event][0] != "Query":
                outside += total
            else:
                edges[nodes[event][1]].add(target)
    # A provider may depend on non-body queries. Keep walking until reaching
    # another body, including earlier results reused from the query cache.
    dependencies = {}
    for key, root in roots.items():
        pending = list(edges.get(key, ()))
        seen = set()
        targets = set()
        while pending:
            k = pending.pop()
            if k in seen:
                continue
            seen.add(k)
            if k in roots:
                targets.add(k)
            else:
                pending.extend(edges.get(k, ()))
        dependencies[key] = targets
        root.update(needs=sorted(targets), reachable_keys=len(seen))
    graph = TopologicalSorter(dependencies)
    graph.prepare()
    batches = []
    while graph.is_active():
        batch = graph.get_ready()
        batches.append(dict(count=len(batch), providers=Counter(roots[k]["provider"] for k in batch),
                            max_ns=max(roots[k]["duration_ns"] for k in batch),
                            inclusive_ns=sum(roots[k]["duration_ns"] for k in batch)))
        graph.done(*batch)
    save(folder / "roots.json", roots)
    return dict(kinds=kinds, provider_threads=threads, blocked_ns=blocked, hits=hits,
                hits_without_provider=external, hits_outside_queries=outside,
                mutation_rejected=mutation, bodies=len(roots), edges=sum(map(len, dependencies.values())),
                batches=batches)
