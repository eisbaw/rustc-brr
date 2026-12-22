"""Reconcile a completed lexer-exports run against isolated stock diagnostics."""

import argparse
from collections import Counter
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import instances as inst
from instances import BASE, check, read, sha

sys.path[:0] = [
    str(BASE / p) for p in ("lexer-runtime-mir", "lexer-exports", "borrowed-aggregates")
]
from reader import Reader
from inputs import STOCK, write
from validate import imported
from consumers import GENERIC, NAMES, collect, verify_outputs as verify_diagnostics
from occurrences import compare_sites


def local(folder, out):
    """Recollect the stock release mono set without modifying any input archive."""
    typed = inst.Image(folder / "typed/QIN5.qin")
    resolved = inst.Image(folder / "resolved/QIN4.qin")
    check(
        (typed.magic, resolved.magic) == (b"QIN5", b"QIN4")
        and all(
            getattr(typed, k) == getattr(resolved, k)
            for k in ("bodies", "owners", "nodes", "args", "edges", "decls")
        ),
        "different source projections",
    )
    paths = {i: row["path"] for i, row in inst.stock["thir"](folder, typed).items()}
    names = {path: i for i, path in paths.items()}
    check(
        len(paths) == len(names) == 74
        and all(names[k] == i for k, i in {**GENERIC, **NAMES}.items()),
        "source identity",
    )
    cmd = [
        STOCK,
        folder / "src/lib.rs",
        "--crate-name=rustc_lexer",
        "--edition=2018",
        *inst.FLAGS,
        "--extern",
        f"unicode_xid={folder.parent}/libunicode_xid.rlib",
        "--crate-type=rlib",
    ]
    inst.manifest(folder / "stock-thir.json", [*map(str, cmd), "-Zunpretty=thir-tree"])
    out.mkdir()
    digests = collect(
        out,
        "local",
        [*cmd, inst.MONO, inst.VERBOSE, "--out-dir", out],
        out / "local.out",
    )
    direct, external = {}, []
    for key in sorted(inst.mono(out / "local.out")):
        path = key.replace("<impl cursor::Cursor<'{erased}>>::", "{impl#1}::")
        path = path.replace("cursor::Cursor::<'{erased}>::", "cursor::{impl#0}::")
        if path in names:
            direct[key] = names[path]
        else:
            check(
                key.startswith(
                    (
                        "std::",
                        "core::",
                        "<std::",
                        "<u8 as core::",
                        "<u8 as std::",
                        "<char as std::",
                        "<&'{erased} std::",
                        "<fn(std::",
                    )
                ),
                ("unknown local", key),
            )
            external.append(key)
    check(len(set(direct.values())) == len(direct) == 28, "local codegen owners")
    return typed, dict(
        owners=paths,
        direct=direct,
        external=external,
        diagnostic=str(out),
        outputs_sha256=digests,
    )


def publication(folder, d, q, inventory, measurement):
    """Compare the private payload and both independently decoded imports."""
    obj = folder / "gpu.o"
    check(sha(obj) == measurement["sha"], "changed object")
    reader = Reader(obj.read_bytes())
    native = read(folder / "gpu.out")["bodies"]
    paths = inventory["owners"]
    omitted = {
        i
        for i, p in paths.items()
        if p.endswith("::assert_fields_are_eq") or p == "cursor::EOF_CHAR"
    }
    check(
        len(native) == len(set(native)) == 71
        and set(paths) - omitted == set(native)
        and set(inventory["direct"].values()) <= set(native),
        "native coverage",
    )
    symbols = Counter()
    for line in subprocess.check_output(
        ["readelf", "-sW", obj], text=True
    ).splitlines():
        fields = line.split()
        if (
            len(fields) == 8
            and fields[3:7] == ["FUNC", "GLOBAL", "DEFAULT", "1"]
            and int(fields[2])
        ):
            symbols[fields[-1]] += 1
    local_symbols = {}
    for i in inventory["direct"].values():
        name = paths[i].split("::")[-1]
        symbol = f"gpu_closure_{i}" if name.startswith("{closure#") else "gpu_" + name
        check(symbols[symbol] == 1, ("missing native code", i, symbol))
        local_symbols[i] = symbol
    check(len(set(local_symbols.values())) == len(local_symbols), "shared local symbol")
    check(
        reader.rows == {i: (p, r) for i, p, r, *_ in q.bodies}, "declaration identities"
    )
    check(reader.scalars == {9: ((2, 0, 0, 0, ()), 0, 0)}, "device EOF")
    # imported() rejects promotions, relocations and unexpected scalar values.
    check(
        imported(d / "metadata") == ({}, {}, Counter(), Counter()), "standalone import"
    )
    bodies, mir, memory, uses = imported(d / "link")
    original, control, pool, expected = imported(folder.parent)
    check(
        bodies.keys() == original.keys() == reader.bodies.keys() and len(bodies) == 35,
        "body inventory",
    )
    for i, b in reader.bodies.items():
        check(
            b.argc == bodies[i][0] == original[i][0]
            and bodies[i][-1] == original[i][-1],
            ("import identity", i),
        )
    literals = Counter(
        (i, x.imm[0])
        for i, b in reader.bodies.items()
        for x in b.code.values()
        if x.op == 4
    )
    check(
        memory == pool == Counter(reader.pool.values())
        and uses == expected == literals,
        "allocation ownership",
    )
    captures = {}
    for i, b in reader.bodies.items():
        for x in b.code.values():
            if x.op != 10:
                continue
            (child,) = x.imm
            ((cid, slot, base, use, root, place, stored, mutable),) = x.captures
            (arg,) = x.args
            env = b.locals[x.dst][2]
            closure = reader.bodies[child]
            check(
                child not in captures
                and closure.kind == 2
                and closure.parent == closure.root == i
                and (cid, slot, base, root) == (child, 0, arg.site, arg.ty)
                and place == root
                and env == closure.locals[1][2] == (13, 0, 0, child, x.params)
                and env[-1][-1][1][-1] == ((1, stored, 0),),
                ("capture binding", child),
            )
            opaque = child == 65
            field = ".0: &str)" if opaque else ".0: &mut &mut F)"
            check(
                field in mir[child] and field in control[child],
                ("imported capture", child),
            )
            if opaque:
                check(
                    (i, use, arg.mode, mutable) == (63, 4, 2, 1) and root == stored,
                    "moved iterator input",
                )
            else:
                check(
                    (use, arg.mode, mutable) == (2, 6, 0)
                    and stored[:2] == (9, 1)
                    and stored[-1][-1][1] == root
                    and root[-1][-1][1][0] == 15,
                    "generic callback borrow",
                )
            captures[child] = dict(parent=i, field=field, environment=env)
    check(set(captures) == {30, 35, 65}, "closure environments")
    return dict(
        native=sorted(native),
        occurrences=compare_sites(reader, q, folder.parent, d / "link", control),
        local_symbols=local_symbols,
        imports={i: b[-1] for i, b in bodies.items()},
        captures=captures,
        scalar=reader.scalars,
        allocations=memory.total(),
        uses=uses.total(),
        promotions=0,
        relocations=0,
    )


def verify_outputs(d, row):
    for kind in ("metadata", "link"):
        artifact = d / kind
        check(
            sha(artifact / "librustc_lexer.rmeta") == row[kind]["metadata"],
            "stale metadata",
        )
        check(
            ("E0597" in (artifact / "escape.err").read_text())
            and not (artifact / "bad.rmeta").exists(),
            "iterator lifetime escape",
        )
    check(
        row["link"]["archive"] == row["clients"]["archive"], "different client archive"
    )
    if d.parent.name == "original":
        check(
            set(row["negative"])
            == {
                "parent",
                "stale",
                "cleanup",
                "omit",
                "literal",
                "dependency",
                "typeck",
                "mir",
            },
            "missing publication guard",
        )
        for label, rejection in row["negative"].items():
            path = d / label
            check(
                read(path / "publish.json")["status"] == 1
                and rejection["reason"] in (path / "publish.err").read_text()
                and not any(path.glob("*.rmeta"))
                and not any(path.glob("*.rlib")),
                ("publication guard", label),
            )


def chain_graph(edges, chains):
    """Exact incoming edges, including multiplicity, at every specialization."""
    expected = Counter((a, b) for chain in chains for a, b in zip(chain, chain[1:]))
    callees = {b for _, b in expected}
    actual = Counter(
        {
            (a, b): n
            for (a, b), n in edges.items()
            if b in callees or b.startswith(inst.PREFIX + "unescape_")
        }
    )
    return actual == expected


def swap_control(edges, chains):
    """Cross two callback pointers of equal ABI and preserve both degree sequences."""
    first = chains[0]
    second = next(chain for chain in chains if chain[0] != first[0])
    a, x = first[-2:]
    b, y = second[-2:]
    changed = edges.copy()
    changed.subtract([(a, x), (b, y)])
    changed.update([(a, y), (b, x)])
    check(
        a != b
        and x != y
        and min(changed.values()) >= 0
        and not chain_graph(+changed, chains),
        "accepted parent swap",
    )
    return [[a, y], [b, x]]


def diagnostic(root, d, case, client):
    src = BASE / "lexer-module/client.rs" if case == "multi" else d / "novel.rs"
    if case == "novel":
        check(
            sha(src) == sha(BASE / "lexer-library/client.rs"), "changed unseen client"
        )
    lib = d / "librustc_lexer.rlib"
    check(
        sha(lib) == client["archive"]
        and sha(d / (case + ".out")) == client[case]["stream"]
        and sha(d / ("exe-" + case)) == client[case]["binary"],
        "stale consumer",
    )
    ll = d / (case + ".ll")
    cmd = [
        STOCK,
        "--edition=2021",
        *inst.FLAGS,
        "--cfg",
        "pristine",
        inst.MONO,
        inst.VERBOSE,
        src,
        "--extern",
        f"rustc_lexer={lib}",
        "-L",
        f"dependency={root}",
        "--emit=llvm-ir",
        "-Cno-prepopulate-passes",
        "-o",
        ll,
    ]
    manifest = d / (case + "-verbose.json")
    inst.manifest(manifest, list(map(str, cmd)))
    mono = d / (case + "-verbose.out")
    digests = verify_diagnostics(manifest, mono, ll)
    keys = inst.mono(mono)
    graph = inst.LLVM(ll)
    check(not graph.pointers(GENERIC.values()), "erased callback")
    return keys, graph.stock_edges(), digests


def stale_controls(stock, device, case):
    """Substitute one actual stock artifact while keeping the candidate invocation."""
    manifest = device / (case + "-verbose.json")
    files = [device / (case + suffix) for suffix in ("-verbose.out", ".ll")]
    rejected = []
    for i, file in enumerate(files):
        swapped = files.copy()
        swapped[i] = stock / file.name
        try:
            verify_diagnostics(manifest, *swapped)
        except ValueError as error:
            check(str(error).startswith("stale diagnostic output"), str(error))
            rejected.append(file.name)
    check(len(rejected) == 2, ("accepted stale diagnostic", case))
    return rejected


def downstream(case, stock, device, names):
    ref, control = stock
    keys, edges = device
    parents = inst.parent_keys(case, ref)
    check(
        ref <= keys and inst.parent_keys(case, keys) == parents,
        ("missing instance", case, ref - keys),
    )
    bindings = inst.specialize(case, parents, NAMES, GENERIC)
    emitted = {name: i for i, name in names.items()}
    originals = dict(emitted)
    targets = {i: "rustc_lexer::" + name for name, i in GENERIC.items()}
    for binding in bindings:
        chain = binding["stock_chain"]
        nodes = binding["stock_nodes"]
        check(
            binding["caller"] in ref and nodes.keys() <= ref,
            "caller type or helper substitution",
        )
        originals.update(nodes)
        emitted.update(nodes)
        # Stock MIR inlined each public wrapper. Reconstruct the extra node
        # from the helper substitution or the byte adapter's parent key.
        public = targets[binding["target"]]
        if binding["byte"]:
            key = next(
                k.removesuffix("::{closure#0}")
                for k in nodes
                if k.startswith(public + "::<")
            )
        else:
            (helper,) = nodes
            key = public + "::<" + helper.split("::<", 1)[1]
        check(key in keys, ("wrapper substitution", key))
        emitted[key] = binding["target"]
        wrapper = public + "::<" + binding["pointer"].replace("::<", "<", 1) + ">"
        binding["actual_chain"] = [chain[0], wrapper, *chain[1:]]
    stock_chains = [x["stock_chain"] for x in bindings]
    chains = [x["actual_chain"] for x in bindings]
    check(
        chain_graph(control, stock_chains) and chain_graph(edges, chains),
        ("changed call binding", case),
    )

    def lexer(s):
        return s.startswith(("rustc_lexer::", "<rustc_lexer::"))

    def rows(counts):
        return [
            [a, b, n] for (a, b), n in sorted(counts.items()) if lexer(a) or lexer(b)
        ]

    check(
        len(list(filter(lexer, ref))) == (19 if case == "multi" else 15),
        "stock lexer coverage",
    )
    return dict(
        stock=sorted(ref),
        added=sorted(keys - ref),
        stock_lexer={k: originals[k] for k in sorted(filter(lexer, ref))},
        emitted_lexer={k: emitted[k] for k in sorted(filter(lexer, keys))},
        parents=parents,
        bindings=bindings,
        rejected_swap=swap_control(edges, chains),
        removed_calls=rows(control - edges),
        added_calls=rows(edges - control),
        identical_keys=keys == ref,
        identical_calls=control == edges,
    )


def run(root):
    check(
        not any(k.startswith("RUSTC_GPU_") for k in os.environ),
        "unexpected GPU override",
    )
    (summary,) = root.glob("exports-*/results.json")
    records = read(summary)
    check(not records["development"], "release compiler required")
    measurements = read(root / "measurements.json")
    out = Path(tempfile.mkdtemp(prefix="mono-", dir=root))
    report = {}
    for case in ("original", "edited"):
        folder = root / case
        q, inventory = local(folder, out / case)
        stock = {
            tag: diagnostic(root, folder, tag, records[case]["stock"])
            for tag in inst.CASES
        }
        result = report[case] = dict(local=inventory)
        for policy in inst.MODES:
            d = summary.parent / case / policy
            row = records[case][policy]
            verify_outputs(d, row)
            info = publication(
                folder / policy, d, q, inventory, measurements[case][policy]["gpu"]
            )
            clients = row["clients"]
            for tag in inst.CASES:
                check(
                    clients[tag]["stream"] == records[case]["stock"][tag]["stream"],
                    "different client output",
                )
                graph = diagnostic(root, d / "link", tag, clients)
                digests = dict(stock=stock[tag][2], actual=graph[2])
                check(
                    digests == clients[tag]["specializations"]["outputs_sha256"],
                    "changed diagnostic invocation",
                )
                proof = info[tag] = downstream(
                    tag, stock[tag][:2], graph[:2], info["imports"]
                )
                proof["stale_rejected"] = stale_controls(folder, d / "link", tag)
                print(
                    case,
                    policy,
                    tag,
                    "bindings",
                    len(proof["bindings"]),
                    "stock",
                    len(proof["stock_lexer"]),
                    "emitted",
                    len(proof["emitted_lexer"]),
                    "extra keys",
                    len(proof["added"]),
                )
            result[policy] = info
        check(result["typed"] == result["resolved"], ("boundary mismatch", case))
    write(root / "original-instances.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    run(parser.parse_args().root.resolve())
