"""Independent imported allocations, helper execution and concrete callback types."""

from pathlib import Path
import runpy

from inputs import STOCK, invoke, require
from validate import imported

BASE = Path(__file__).resolve().parents[1]
instances = runpy.run_path(str(BASE / "lexer-instances/instances.py"))
probe = runpy.run_path(str(BASE / "whole-instances/probe.py"))
GENERIC = {
    "unescape::unescape_" + n: i
    for n, i in zip(("str", "byte_str", "raw_str", "raw_byte_str"), (24, 28, 31, 33))
}
NAMES = {
    "unescape::unescape_str_or_byte_str": 43,
    "unescape::unescape_raw_str_or_byte_str": 47,
    "unescape::unescape_byte_str::{closure#0}": 30,
    "unescape::unescape_raw_byte_str::{closure#0}": 35,
}


def compare_allocations(original, emitted):
    _, _, memory, uses = imported(emitted)
    require(
        imported(original)[2:] == (memory, uses),
        "allocation data or owning body changed",
    )
    return dict(allocations=sum(memory.values()), uses=sum(uses.values()))


def concrete(root, d, case):
    src = BASE / "lexer-module/client.rs" if case == "multi" else d / "novel.rs"
    cmd = [
        STOCK,
        "--edition=2021",
        *instances["FLAGS"],
        "--cfg",
        "pristine",
        instances["MONO"],
        instances["VERBOSE"],
        src,
        "--extern",
        f"rustc_lexer={d}/librustc_lexer.rlib",
        "-L",
        f"dependency={root}",
        "--emit=llvm-ir",
        "-Cno-prepopulate-passes",
        "-o",
        d / (case + ".ll"),
    ]
    invoke(d, case + "-verbose", cmd)
    keys = instances["mono"](d / (case + "-verbose.out"))
    parents = instances["parent_keys"](case, keys)
    edges = instances["specialize"](case, parents, NAMES, GENERIC)
    for edge in edges:
        require(
            edge["caller"] in keys and edge["stock_nodes"].keys() <= keys,
            ("generic identity", edge),
        )
    graph = instances["LLVM"](d / (case + ".ll"))
    require(not graph.pointers(GENERIC.values()), "erased callback forwarder")
    return keys, parents, graph.stock_edges()


def verify(root, stock, d, case):
    keys, parents, edges = concrete(root, d, case)
    ref, expected, control = stock
    require(parents == expected, ("parent substitutions", d))
    # Host inlining decisions change the number of intermediate calls.
    # Preserve exact raw keys and edges even when the public output agrees.
    lexer = lambda s: s.startswith(("rustc_lexer::", "<rustc_lexer::"))

    require(
        not (ref - keys), ("missing original specializations", sorted(ref - keys)[:2])
    )
    require(
        len(list(filter(lexer, ref))) == (19 if case == "multi" else 15),
        "stock lexer coverage",
    )

    def paths(c):
        return [[a, b, n] for (a, b), n in sorted(c.items()) if lexer(a) or lexer(b)]

    return dict(
        missing=sorted(ref - keys),
        added=sorted(keys - ref),
        parents=parents,
        original_lexer=sorted(filter(lexer, ref)),
        emitted_lexer=sorted(filter(lexer, keys)),
        stock_edges=paths(control),
        actual_edges=paths(edges),
    )


def executed(d):
    # The legacy machine-code entry points remain in the object. If one
    # were still used as a callback bridge, patching it would change execution.
    src = d / "exe-multi"
    for n in GENERIC.values():
        clone = d / ("trap-erased-" + str(n))
        probe["patch"](src, clone, f"gpu_rust_{n}", trap=True)
        invoke(d, "erased-" + str(n), ["timeout", "8", clone])
        require(
            (d / ("erased-" + str(n) + ".out")).read_bytes()
            == (d / "multi.out").read_bytes(),
            n,
        )
    return [
        probe["require_trap"](src, d / f"trap-{n}", f"gpu_rust_{n}")
        for n in (40, 45, 49)
    ]
