"""Reconcile printed downstream mono items with the public Rust ABI."""
from collections import Counter
import re
from stock import check


def methods(folder, refs, generated):
    text = (folder/"stock-thir.out").read_text()
    result = {}
    for owner in generated:
        pat = rf"^DefId\(0:{owner} ~ .*\):\nparams: \[\n    Param {{\n        ty: &'{{erased}} ([\w:]+)\n"
        receiver, = re.findall(pat, text, re.M)
        method = refs[owner]["path"].split("::")[-1]
        check((receiver, method) not in result, ("ambiguous receiver", receiver, method))
        result[receiver, method] = owner
    return result


def exports(inventory, refs):
    # Synthetic publication items shift rustc's later DefIds. Join by exact
    # paths, retaining both numbers to avoid aliasing generated trait methods.
    paths = {v["path"]: k for k,v in refs.items()}
    check(len(paths) == len(refs), "ambiguous definitions")
    wrappers, generic = {}, []
    for line in inventory["exports"]:
        kind, published, path = re.fullmatch(r"(concrete|instance) 0:(\d+)::(\S+)(?: args=.*)?", line).groups()
        key = paths[path]
        check(key not in wrappers, ("duplicate export", line))
        wrappers[key] = dict(kind=kind, published=int(published), path=path)
    for table, entry in inventory["bodies"]:
        if table == "trivial_const":
            check(entry == "Const ::cursor::EOF_CHAR", entry)
            continue
        check(table == "optimized_mir" and entry.startswith("Fn ::"), entry)
        path = entry[5:]
        key = paths[path]
        check(key not in wrappers, ("duplicate generic", entry))
        wrappers[key] = dict(kind="generic", path=path)
        generic.append(key)
    check(generic == [24,28,31,33] and len(wrappers) == 37, "unexpected Rust ABI")
    return wrappers, generic


def mono(path):
    rows = Counter()
    for line in path.read_text().splitlines():
        # Fully qualified closure spans except for the relocated copy of
        # novel.rs. Repeated printed rows are meaningful, even when rustc
        # omits the enclosing generic substitution from the displayed name.
        m = re.fullmatch(r"MONO_ITEM fn (.+) @@ .+", line)
        check(m, ("unknown mono item", line))
        row = re.sub(r"/[^ }]+/novel\.rs:", "novel.rs:", m[1])
        rows[row] += 1
    check(rows, ("missing instance data", path))
    return rows


def local(row):
    return row.startswith(("rustc_lexer::", "<rustc_lexer::"))


def callback_sites(source):
    sites = {}
    for lineno, line in enumerate(source.read_text().splitlines(), 1):
        m = re.search(r"\b(unescape_\w+)\(\w+, &mut (\|[^|]*\|)", line)
        if m:
            span = f"{lineno}:{m.start(2)+1}: {lineno}:{m.end(2)+1}"
            sites[m[1]] = span
    return sites


def callsites(rows, client, names, sites, multiplicity, generic, cargo=False):
    """Match helper specializations, byte adapters and emitted generic wrappers by span."""
    result = {}
    for name, span in sites.items():
        public = "unescape::" + name
        key = names[public]
        check(key in generic, name)
        file = r"[^}]+/lexer-callbacks/client\.rs" if client == "multi" else r"novel\.rs"
        file = r"src/main\.rs" if cargo else file
        closure = r"\{closure@" + file + ":" + span + r"\}"
        if cargo:
            pattern = "rustc_lexer::" + public + "::<" + closure + ">"
            result[pattern] = key
            continue
        if "byte" in name:
            pattern = "rustc_lexer::" + public + "::<" + closure + r">::\{closure#0\}"
            result[pattern] = names[public+"::{closure#0}"]
            closure = r"\{closure@rustc_lexer::" + public + "<" + closure + r">::\{closure#0\}\}"
        helper = "unescape::unescape_" + ("raw_" if "raw" in name else "") + "str_or_byte_str"
        result["rustc_lexer::" + helper + "::<" + closure + ">"] = names[helper]
    selected = {}
    for pattern, key in result.items():
        found = [row for row in rows if re.fullmatch(pattern, row)]
        check(len(found) == 1 and rows[found[0]] == multiplicity, (pattern, found, multiplicity))
        selected[found[0]] = key
    return selected


def compare(stock, folder, report, refs, methods, generic):
    from pathlib import Path
    link = folder/"link"
    consumer = folder/"consumer"
    novel = stock/"novel.rs"
    check(novel.read_bytes() == (link/"novel.rs").read_bytes() == (consumer/"src/main.rs").read_bytes(),
          "novel client changed")
    names = {r["path"]: key for key, r in refs.items()}
    multi = Path(__file__).resolve().parents[1]/"lexer-callbacks/client.rs"
    result = {}
    for case, source in [("multi", multi), ("novel", novel)]:
        check((stock/(case+".out")).read_bytes() == (link/(case+".out")).read_bytes(), case)
        left, right = (mono(base/(case+"-build.out")) for base in (stock, link))
        prefix = "collect::<" if case == "novel" else "escapes::library::stream::<"
        def parents(rows):
            return {r for r in rows if r.startswith(prefix) and "::{closure#" not in r}
        outer = parents(left)
        check(outer == parents(right), ("client roots", case))
        if case == "novel":
            check(outer == {"collect::<7>", "collect::<11>"}, outer)
        else:
            check(len(outer) == 3, outer)
        sites = callback_sites(source)
        check(len(sites) == (2 if case == "novel" else 4), sites)
        caller = {f"{p}::{{closure#{i}}}" for p in outer for i in range(len(sites))}
        check(all(left[row] == right[row] == 1 for row in caller), ("caller closure", case))
        matched = callsites(left, case, names, sites, len(outer), generic)
        for row in left:
            if row == "rustc_lexer::tokenize::{closure#0}":
                matched[row] = names[row.removeprefix("rustc_lexer::")]
            trait = re.fullmatch(r"<rustc_lexer::([\w:]+) as std::([\w:]+)>::(\w+)", row)
            if trait:
                receiver, interface, name = trait.groups()
                check(interface == {"fmt":"fmt::Debug", "eq":"cmp::PartialEq", "cmp":"cmp::Ord"}[name], row)
                matched[row] = methods[receiver, name]
        check(set(matched) == {row for row in left if local(row)}, ("unclassified item", case))
        check(not any(local(row) for row in right), ("unexpected downstream lexer definition", case))
        check(sum(left[x] for x in matched) == (15 if case == "novel" else 19), (case, matched))
        traps = report["clients"][case]["traps"]
        check(traps and all(t["exit"] == -5 for t in traps), ("runtime evidence", case))
        result[case] = dict(stock_rows=left.total(), accelerated_rows=right.total(),
                            shared_rows=(left & right).total(), caller_closures=sorted(caller),
                            stock_lexer={row:dict(body=k, multiplicity=left[row]) for row,k in matched.items()},
                            accelerated_lexer={}, stock_only=left-right, accelerated_only=right-left,
                            trapped=sorted(t["symbol"] for t in traps))
    diagnostic = mono(consumer/"cargo.out")
    wrappers = callsites(diagnostic, "novel", names, callback_sites(novel), 2, generic, cargo=True)
    check(set(wrappers) == {row for row in diagnostic if local(row)}, "unclassified Cargo item")
    check((consumer/"linked.out").read_bytes() == (stock/"novel.out").read_bytes(), "Cargo output")
    trap = report["cargo_consumer"]["trap"]
    check(trap["symbol"] == "gpu_rust_24" and trap["exit"] == -5, trap)
    result["mir_opt_0"] = {r:dict(wrapper=k, multiplicity=diagnostic[r]) for r,k in wrappers.items()}
    return result
