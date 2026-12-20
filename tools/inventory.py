"""Profile the frozen release graph and independently dump pre-optimization MIR CFGs."""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import statistics
import tempfile

import baseline
import control
import corpus
import report
import trace


def parse_graph(mir, dot):
    """Keep ordered successors including duplicate targets and unwind edges."""
    blocks = re.findall(r"^    bb(\d+)( \(cleanup\))?: \{$", mir, re.M)
    indices = list(range(len(blocks)))
    if not blocks or [int(i) for i, _ in blocks] != indices:
        raise ValueError("Non-contiguous MIR basic blocks")
    if not dot.startswith("digraph Mir_") or not dot.rstrip().endswith("}"):
        raise ValueError("Incomplete graph")
    nodes = []
    successors = [[] for _ in blocks]
    for line in dot.splitlines():
        if not line.lstrip().startswith("bb"):
            continue
        node = re.match(r'^    bb(\d+)__\d+_\d+ \[shape=', line)
        if node:
            nodes.append(int(node[1]))
            continue
        edge = re.fullmatch(r'    bb(\d+)__\d+_\d+ -> bb(\d+)__\d+_\d+ \[label=".*"\];', line)
        if not edge or max(int(edge[1]), int(edge[2])) >= len(blocks):
            raise ValueError(f"Unknown or out-of-range edge {line}")
        successors[int(edge[1])].append(int(edge[2]))
    if nodes != indices:
        raise ValueError("Graph and MIR disagree on basic blocks")
    reached = set()
    todo = [0]
    while todo:
        node = todo.pop()
        if node not in reached:
            reached.add(node)
            todo.extend(successors[node])
    return dict(successors=successors, cleanup=[int(i) for i, flag in blocks if flag],
                unreachable=sorted(set(indices) - reached))


def check_role(role, rustc):
    expected = control.CANDIDATE_RUSTC if role == "candidate" else control.RUSTC
    if str(expected) != rustc:
        raise ValueError(f"Wrong compiler for {role}: {rustc}")


def artifacts(output):
    events = map(json.loads, (output / "cargo.jsonl").read_text().splitlines())
    units = [m for m in events if m["reason"] == "compiler-artifact"]
    if not units or any(m["fresh"] for m in units):
        raise ValueError(f"{output}: empty or cached build")
    return Counter(m["target"]["name"].replace("-", "_") for m in units)


def validate_profile(path, role):
    rustc = json.loads((path / "flags.json").read_text())["rustc"]
    check_role(role, rustc)
    invocations = re.findall(r"Running `(\S+) --crate-name ", (path / "cargo.stderr").read_text())
    crates = artifacts(path)
    # Cargo probes the target as ___ and proc_macro2 runs a metadata-only
    # compiler probe from its build script under the same name as its library.
    linked, probes = {}, []
    for file in path.glob("*.mm_profdata"):
        crate, pid = file.stem.rsplit("-", 1)
        queries = json.loads(file.with_suffix(".json").read_text())["query_data"]
        if any(q["label"] == "link_binary" for q in queries):
            linked[int(pid)] = crate
        elif crate in ("___", "proc_macro2"):
            probes.append(file.name)
        else:
            raise ValueError(f"{file}: missing link event")
    profiles = Counter(linked.values())
    if invocations != [rustc] * crates.total() or profiles != crates:
        raise ValueError(f"{path}: missing profile or wrong compiler invocations {invocations}")
    return dict(report.trace(path, sensitivity=True, linked=linked), probes=sorted(probes))


def dump_env(target, dump, flags):
    return dict(corpus.build_env(target), PROFILE_DUMP=str(dump), RUSTFLAGS=flags,
                PROFILE_RUSTC=os.environ["RUSTC"], RUSTC_WRAPPER=str(control.ROOT / "tools/dump_cfg.py"))


def dump_graphs(path, case, args, expected, flags):
    dump = path / "units"
    dump.mkdir(parents=True)
    # Keep dump I/O and wrapper overhead out of the query trace.
    with tempfile.TemporaryDirectory(dir=path) as target:
        env = dump_env(target, dump, flags)
        (path / "flags.json").write_text(json.dumps(dict(flags=env["RUSTFLAGS"], rustc=env["RUSTC"])))
        baseline.invoke(corpus.build_command(case, "release"), corpus.SUITE, env, path / "cargo")
        corpus.check_output(Path(target) / "release" / case, args, expected)
    units = sorted(dump.iterdir())
    if Counter(u.name.rsplit("-", 1)[0] for u in units) != artifacts(path):
        raise ValueError(f"{path}: missing unit directories")
    bodies, totals, histogram = {}, Counter(), Counter()
    with (path / "graphs.jsonl").open("x") as stream:
        for unit in units:
            docs = sorted(unit.glob("*.runtime-post-cleanup.after.dot"))
            if {p.with_suffix(".mir") for p in docs} != set(unit.glob("*.mir")):
                raise ValueError(f"{unit}: missing graph or MIR dump")
            bodies[unit.name] = len(docs)
            for doc in docs:
                try:
                    graph = parse_graph(doc.with_suffix(".mir").read_text(), doc.read_text())
                except ValueError as error:
                    raise ValueError(f"{doc}: {error}") from error
                edges = graph["successors"]
                totals.update(bodies=1, blocks=len(edges), edges=sum(map(len, edges)),
                              cleanup=len(graph["cleanup"]), unreachable=len(graph["unreachable"]))
                histogram[len(edges)] += 1
                graph.update(package=case, unit=unit.name, body=doc.name.removesuffix(".runtime-post-cleanup.after.dot"))
                print(json.dumps(graph, separators=(",", ":")), file=stream)
    if not totals:
        raise ValueError(f"{case}: no MIR graphs")
    with (path / "graphs.jsonl").open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return dict(totals, units=bodies, largest=max(histogram), block_histogram=dict(histogram),
                graphs_sha256=digest)


def inventory(root, role, flags, graphs):
    switches = [k for k in os.environ if k.startswith(("RUSTC_GPU_", "GPU_", "FLAT_THREADS"))]
    if switches:
        raise SystemExit(f"Unset unverified experimental switches: {sorted(switches)}")
    trace.trace(root, candidate=role == "candidate", modes=("default",), rustflags=flags)
    check_role(role, os.environ["RUSTC"])
    rows = {}
    for case, (args, expected) in corpus.cases().items():
        profile = root / case / "default"
        row = rows[case] = validate_profile(profile, role)
        row["trace_sha256"] = control.tree_digest(profile, ["."])
        print(case, row, flush=True)
        if graphs:
            row["cfg"] = dump_graphs(root / case / "mir", case, args, expected, flags)
            print(case, "bodies", row["cfg"]["bodies"], "blocks", row["cfg"]["blocks"], flush=True)
    means = {k: statistics.geometric_mean(r[k] for r in rows.values())
             for k in ("model_speedup", "earlier_speedup", "combined_speedup")}
    result = dict(role=role, switches=switches, flags=flags, means=means, packages=rows)
    (root / "inventory.json").write_text(json.dumps(result, indent=2))
    print(means)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--role", choices=["control", "candidate"], default="control")
    parser.add_argument("--rustflags", default="")
    parser.add_argument("--no-graphs", action="store_true", help="Only profile the release builds")
    options = parser.parse_args()
    inventory(options.directory.resolve(), options.role, options.rustflags, not options.no_graphs)
