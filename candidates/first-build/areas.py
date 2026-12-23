import collections, re
t = collections.defaultdict(collections.Counter); fn = None; T = collections.Counter()
for l in open("/tmp/eo-cg/official.cg"):
    if l.startswith("events:"): ev = l.split()[1:]
    elif l.startswith("fn="): fn = l[3:-1]
    elif l[0].isdigit() and fn: v = collections.Counter(dict(zip(ev, map(int, l.split()[1:])))); t[fn].update(v); T.update(v)
G = [("type checking of bodies", r"rustc_hir_typeck"), ("trait selection and solving", r"rustc_trait_selection|rustc_next_trait_solver"), ("type inference, unification", r"rustc_infer|ena::|unify"), ("types: folding, interning, relating", r"rustc_type_ir|rustc_middle::ty"), ("borrow check", r"borrowck"), ("building MIR", r"rustc_mir_build"), ("MIR passes", r"rustc_mir_(transform|dataflow)|rustc_const_eval"), ("query system", r"rustc_query|QueryCtxt|query_impl|rustc_data_structures::(sharded|vec_cache)"), ("source to tree, names", r"rustc_(parse|lexer|expand|resolve|ast|ast_lowering)\b"), ("metadata", r"rmeta|rustc_metadata|Encodable"), ("lints", r"rustc_lint|rustc_passes|rustc_privacy"), ("malloc and free", r"malloc|_rjem|je_|arena_|tcache|calloc|sdallocx"), ("memcpy, memset", r"memcpy|memset|memmove"), ("hashing, hash tables", r"hashbrown|SipHasher|FxHasher|StableHash"), ("loader", r"^_dl_|do_lookup")]
g = collections.defaultdict(collections.Counter)
for f, v in t.items(): g[next((n for n, r in G if re.search(r, f)), "other")].update(v)
s = lambda v: "  ".join(f"{k} {100 * sum(v[x] for x in e) / sum(T[x] for x in e):5.1f}%" for k, e in (("instr", ["Ir"]), ("L1 miss", ["D1mr", "D1mw"]), ("memory", ["DLmr", "DLmw"]), ("mispred", ["Bcm", "Bim"])))
for n, v in sorted(g.items(), key=lambda x: -x[1]["Ir"]): print(f"{n:36}{s(v)}")
print()
for f, v in sorted(t.items(), key=lambda x: -x[1]["Ir"])[:26]: print(f"{s(v)}  {f[:120]}")
