"""Audit pristine mono substitutions and reified callbacks against frozen lexer archives."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

BASE = Path(__file__).resolve().parents[1]
Image = runpy.run_path(str(BASE/"typed-declarations/image.py"))["Image"]
stock = runpy.run_path(str(BASE/"lexer-mir/stock.py"))
check = stock["check"]
FLAGS = ["-Copt-level=3", "-Ccodegen-units=1", "-Cpanic=unwind", "-Cembed-bitcode=no", "--cap-lints=allow"]
MONO, VERBOSE = "-Zprint-mono-items=yes", "-Zverbose-internals=yes"
MODES = ("typed", "resolved")
CASES = ("multi", "novel")
PREFIX = "rustc_lexer::unescape::"


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(path, expected, status=0):
    record = read(path)
    check(record["status"] == status and not record["extra"] and record["cmd"] == expected,
          ("unexpected invocation", path, record))
    return record["cmd"]


def execute(folder, tag, args, status=0):
    proc = subprocess.run(args, capture_output=True, timeout=60, cwd=folder)
    out = folder/(tag+".out")
    out.write_bytes(proc.stdout)
    (folder/(tag+".err")).write_bytes(proc.stderr)
    (folder/(tag+".json")).write_text(json.dumps(dict(cmd=args, cwd=str(folder),
        status=proc.returncode, stdout=sha(out)), indent=2)+"\n")
    check(proc.returncode == status, (folder, tag, proc.returncode, proc.stderr[-800:]))
    return out


def mono(path):
    # Retain exact keys, including all closure captures, shims and const arguments.
    rows = []
    units = set()
    for line in path.read_text().splitlines():
        match = re.fullmatch(r"MONO_ITEM fn (.+) @@ (\S+)\[\w+\]", line)
        check(match, ("unknown mono row", path, line))
        rows.append(match[1])
        units.add(match[2])
    check(len(units) == 1 and len(rows) == len(set(rows)), ("ambiguous printed keys", path))
    return set(rows)


def directories(root):
    return dict(stock=root/"stock", **{m:root/m/"lexer/link" for m in MODES})


def local(root, out, rustc, controls):
    d = root/"stock"
    source = Path(read(d/"publish.json")["cmd"][1])
    check(str(source).endswith("/rustc_lexer-0.1.0/src/lib.rs") and source.is_absolute(), source)
    cmd = manifest(d/"publish.json", [rustc, str(source), "--crate-name=rustc_lexer",
        "--edition=2018", *FLAGS, "--extern", f"unicode_xid={root}/libunicode_xid.rlib",
        "--crate-type=rlib", "-Zmetadata-crate-hash", "--out-dir", str(d), "--emit=metadata,link"])
    # The THIR reader consumes only this independent control, outside publication.
    thir = execute(out,"stock-thir",cmd[:cmd.index("--crate-type=rlib")]+["--crate-type=lib","-Zunpretty=thir-tree"])
    cmd[cmd.index("--out-dir")+1] = str(out)
    items = mono(execute(out,"local",cmd+[MONO,VERBOSE]))
    q = Image(root/"typed/lexer/QIN5.qin")
    resolved = Image(root/"resolved/lexer/QIN4.qin")
    check((q.magic,resolved.magic) == (b"QIN5",b"QIN4") and
          all(getattr(q,k)==getattr(resolved,k) for k in ("bodies","owners","nodes","args","edges","decls")),
          "QIN body identity")
    refs = stock["thir"](out,q)
    paths = {i:r["path"] for i,r in refs.items()}
    names = {path:i for i,path in paths.items()}
    check(len(names)==len(paths)==74, "body identity")
    derive = {}
    text = thir.read_text()
    for i, path in paths.items():
        name = path.split("::")[-1]
        if name in ("fmt","eq","cmp"):
            receiver, = re.findall(rf"^DefId\(0:{i} ~ .*\):\nparams: \[\n    Param {{\n        ty: &'{{erased}} ([\w:]+)\n",text,re.M)
            interface = {"fmt":"fmt::Debug","eq":"cmp::PartialEq","cmp":"cmp::Ord"}[name]
            derive[f"<rustc_lexer::{receiver} as std::{interface}>::{name}"] = i
    direct, dependencies = {}, []
    for row in sorted(items):
        if row.startswith(("std::","core::","<std::","<u8 as core::","<u8 as std::","<char as std::",
                           "<&'{erased} std::","<fn(std::")):
            dependencies.append(row)
            continue
        path = row.replace("<impl cursor::Cursor<'{erased}>>::","{impl#1}::")
        path = path.replace("cursor::Cursor::<'{erased}>::","cursor::{impl#0}::")
        direct[row] = names[path]
    check(len(set(direct.values()))==len(direct), "duplicate local owner")
    publications = {}
    for mode in MODES:
        folder = root/mode/"lexer"
        inventory = read(folder/"link/inventory.json")
        current = read(folder/"gpu.out")
        record = controls[mode]["gpu"]
        check(current["error"]==0 and current["bodies"]==record["bodies"] and
              sha(folder/"gpu.o")==record["sha"], ("publication changed", mode))
        bodies = set(current["bodies"])
        obligations = {n for n,path in paths.items() if path.endswith("::assert_fields_are_eq") or
                       path=="cursor::EOF_CHAR"}
        check(obligations == set(paths)-bodies and len(bodies)==len(current["bodies"])==71,
              ("unexpected private inventory",mode))
        exports = {}
        for line in inventory["exports"]:
            kind, key, path = re.fullmatch(r"(instance|concrete) 0:(\d+)::(\S+)(?: args=.*)?",line).groups()
            check(path not in exports, ("duplicate export",path))
            exports[path] = dict(private=names[path],published=int(key),kind=kind,key=line)
        generic = {s[5:]:names[s[5:]] for table,s in inventory["bodies"] if table=="optimized_mir" and s.startswith("Fn ::")}
        check(len(exports)==33 and len(generic)==inventory["tables"]["optimized_mir"]==4,
              ("export inventory",mode))
        publications[mode] = dict(private=sorted(bodies),compile_time=sorted(obligations),
            exports=exports,generic=generic,private_without_local_stock=sorted(bodies-set(direct.values())))
    check(publications["typed"]==publications["resolved"],"different local publications")
    return dict(paths={str(i):p for i,p in paths.items()},stock_lexer=direct,stock_external=dependencies,
                publications=publications,stock_diagnostic_rlib=sha(out/"librustc_lexer.rlib"),
                stock_source=sha(source)), names, derive


def consumers(root, out, rustc, controls):
    results = {}
    for mode, folder in directories(root).items():
        lib = folder/"librustc_lexer.rlib"
        expected = controls[mode]["clients"]
        check(sha(lib)==expected["archive"], ("changed archive",mode))
        base = out/mode
        base.mkdir()
        if mode in MODES:
            # Preserve the lifetime guard even in the independent replay.
            cmd = manifest(folder/"escape.json",[rustc,"--emit=metadata","--edition=2021",
                "--extern",f"rustc_lexer={lib}","-L",f"dependency={root}",str(BASE/"lexer-iterator/escape.rs"),
                "-o",str(folder/"escaped.rmeta")],1)
            cmd[-1] = str(base/"escaped.rmeta")
            execute(base,"escape",cmd,1)
            check(b"error[E0597]" in (base/"escape.err").read_bytes() and not Path(cmd[-1]).exists(),
                  ("lifetime guard",mode))
        results[mode] = dict(archive=sha(lib))
        for case in CASES:
            src = BASE/"lexer-module/client.rs" if case=="multi" else folder/"novel.rs"
            if case=="novel":
                check(sha(src)==sha(BASE/"lexer-library/client.rs"), ("changed novel",mode))
            cmd = manifest(folder/(case+"-build.json"),[rustc,"--edition=2021",*FLAGS,
                "--cfg","pristine",MONO,str(src),"--extern",f"rustc_lexer={lib}",
                "-L",f"dependency={root}","-o",str(folder/("exe-"+case))])
            run = manifest(folder/(case+".json"),["timeout","8",cmd[-1]])
            dest = base/case
            dest.mkdir()
            exe = str(dest/"exe")
            args = cmd[:-2]+[VERBOSE]
            ordinary = execute(dest,"optimized",args+["-o",exe,"--emit=link,llvm-ir="+str(dest/"optimized.ll")])
            stream = execute(dest,"run",run[:-1]+[exe])
            check(sha(stream)==expected[case]["stream"]==sha(folder/(case+".out"))==
                  sha(root/"stock"/(case+".out")), ("consumer output",mode,case))
            diagnostic = execute(dest,"diagnostic",args+["--emit=llvm-ir","-o",str(dest/"diagnostic.ll"),
                                                           "-Cno-prepopulate-passes"])
            check(mono(ordinary)==mono(diagnostic), ("changed mono inventory",mode,case))
            results[mode][case] = dict(source=sha(src),output=sha(stream),binary=sha(Path(exe)))
        check(sha(lib)==expected["archive"], ("overwritten archive",mode))
    return results


def parent_keys(case, items):
    """Parse only the two consumer parent forms. Preserve complete nested type keys."""
    path = "collect" if case=="novel" else "escapes::library::stream"
    result = {}
    for key in sorted(items):
        if not (key.startswith(path+"::<") and key.endswith(">")):
            continue
        arg = key[len(path)+3:-1]
        if case=="novel":
            m = re.fullmatch(r"ValTree\(Leaf\((0x[\da-f]+)\): usize\)",arg)
            check(m, ("unknown const substitution",key))
            value = int(m[1],16)
            llvm = f"novel::collect::<{value}>"
            upvars = f"(&'{{erased}} mut [u64; {arg}], &'{{erased}} mut usize)"
        else:
            m = re.fullmatch(r'\{([\w:]+(?:::\{closure#\d+\})+) closure_kind_ty=i16 '
                r'closure_sig_as_fn_ptr_ty=extern "rust-call" fn\(\(\[u64; ValTree\(Leaf\(0x0+4\): usize\)\],\)\) '
                r'upvar_tys=(\(.+\))\}', arg)
            check(m, ("unknown closure substitution",key))
            value = m[1]
            llvm = f"client::{path}::<client::{value}>"
            upvars = f"(&'{{erased}} mut {arg},)"
        check(llvm not in result, ("ambiguous parent",llvm))
        result[llvm] = dict(key=key,argument=arg,value=value,upvars=upvars)
    expected = {7,11} if case=="novel" else {"escapes::main::{closure#0}",
        "escapes::main::{closure#1}","unwind::{closure#0}::{closure#0}"}
    check({x["value"] for x in result.values()}==expected, ("unexpected parents",case,result.keys()))
    return result


def callback(path, ty, captured):
    return ("{"+path+' closure_kind_ty=i16 closure_sig_as_fn_ptr_ty=extern "rust-call" '
            f"fn((std::ops::Range<usize>, std::result::Result<{ty}, rustc_lexer::unescape::EscapeError>)) "
            "upvar_tys="+captured+"}")


def specialize(case, parents, names, generic):
    """Reconstruct complete stock keys from each independently observed parent."""
    src = BASE/("lexer-library/client.rs" if case=="novel" else "lexer-callbacks/client.rs")
    functions = re.findall(r"\b(unescape_\w+)\(\w+, &mut \|",src.read_text())
    check(len(set(functions))==len(functions)==(2 if case=="novel" else 4),functions)
    edges = []
    for llvm,parent in parents.items():
        for index,name in enumerate(functions):
            public = "unescape::"+name
            suffix = f"::{{closure#{index}}}"
            caller = parent["key"]+suffix
            ptr = llvm+suffix
            byte = "byte" in name
            sub = callback(caller.replace("::<","<",1), "u8" if byte else "char", parent["upvars"])
            short = ptr.replace("::<","<",1)
            nodes, chain = {}, [llvm]
            if byte:
                wrapper = PREFIX+name
                nodes[wrapper+"::<"+sub+">::{closure#0}"] = names[public+"::{closure#0}"]
                chain.append(wrapper+"::<"+short+">::{closure#0}")
                short = wrapper+"<"+short+">::{closure#0}"
                sub = callback(wrapper+"<"+sub+">::{closure#0}","char",
                               "(&'{erased} mut &'{erased} mut "+sub+",)")
            helper = "unescape_"+("raw_" if "raw" in name else "")+"str_or_byte_str"
            nodes[PREFIX+helper+"::<"+sub+">"] = names["unescape::"+helper]
            chain.insert(1,PREFIX+helper+"::<"+short+">")
            edges.append(dict(parent=llvm,caller=caller,target=generic[public],pointer=ptr,
                              byte=byte,stock_nodes=nodes,stock_chain=chain+[ptr]))
    return edges


class LLVM:
    """Resolve IR symbols via their adjacent demangled definition comments."""
    def __init__(self,path):
        self.by_symbol = {}
        self.body = {}
        text = path.read_text()
        for m in re.finditer(r"^; ([^\n]+)\n(?:; Function Attrs:[^\n]+\n)?"
                             r"define [^\n]*?@(\w+)\([^\n]*\{\n(.*?)^\}",text,re.M|re.S):
            name,symbol,body = m.groups()
            check(symbol not in self.by_symbol, ("duplicate LLVM symbol",symbol))
            self.by_symbol[symbol] = name
            self.body[symbol] = body

    def stock_edges(self):
        edges = Counter()
        for symbol,body in self.body.items():
            for dest in re.findall(r"\b(?:call|invoke) [^\n@]*@(\w+)\(",body):
                if dest in self.by_symbol:
                    edges[self.by_symbol[symbol],self.by_symbol[dest]] += 1
        return edges

    def pointers(self, targets):
        rows = []
        for symbol,body in self.body.items():
            for target,args in re.findall(r"\b(?:call|invoke) void @gpu_rust_(\d+)\(([^\n]+)",body):
                target = int(target)
                if target in targets:
                    match = re.search(r", ptr [^,]*?@(\w+)\)(?:,|$)",args)
                    check(match, ("unresolved callback",target,args))
                    rows.append((self.by_symbol[symbol],target,self.by_symbol[match[1]]))
        return sorted(rows)


def swapped(rows):
    # Exchange actual pointers between otherwise valid calls to the same entry.
    # Both parent and destination multisets are unchanged.
    changed = list(rows)
    a, target, x = rows[0]
    i = next(i for i,(b,t,y) in enumerate(rows) if t==target and b!=a and x!=y)
    b, _, y = rows[i]
    changed[0], changed[i] = (a,target,y), (b,target,x)
    check(Counter(r[:2] for r in rows)==Counter(r[:2] for r in changed) and
          Counter(r[2] for r in rows)==Counter(r[2] for r in changed), "control changed cardinalities")
    return changed


def consumer_graph(out,case,names,derive,generic):
    dirs = {m:out/m/case for m in ("stock",*MODES)}
    items = {m:mono(d/"optimized.out") for m,d in dirs.items()}
    keys = items["stock"]
    parents = parent_keys(case,keys)
    edges = specialize(case,parents,names,generic)
    check(items["typed"]==items["resolved"], ("boundary changes",case))
    stock_ir = LLVM(dirs["stock"]/"diagnostic.ll").stock_edges()
    lexer = {**derive, "rustc_lexer::tokenize::{closure#0}":names["tokenize::{closure#0}"]}
    matched = {k:v for k,v in lexer.items() if k in keys}
    projected = []
    for edge in edges:
        check(edge["caller"] in keys and edge["caller"] in items["typed"], ("caller",edge))
        for k,owner in edge["stock_nodes"].items():
            check(k in keys and k not in matched, ("missing or repeated specialization",k))
            matched[k] = owner
        chain = edge["stock_chain"]
        for pair in zip(chain,chain[1:]):
            check(stock_ir[pair] == 1, ("missing or repeated stock call",pair,stock_ir[pair]))
        projected.append((edge["parent"],edge["target"],edge["pointer"]))
    def belongs(k):
        return k.startswith(("rustc_lexer::","<rustc_lexer::"))
    check(set(matched)=={k for k in keys if belongs(k)}, ("unclassified stock instances",case))
    check(not any(belongs(k) for k in items["typed"]), ("unexpected consumer lexer body",case))
    actual = {}
    for mode in MODES:
        folder = dirs[mode]
        check(parent_keys(case,items[mode])==parents, ("different parent substitutions",mode,case))
        observed = LLVM(folder/"diagnostic.ll").pointers(generic.values())
        def differences(rows):
            return Counter(projected)-Counter(rows),Counter(rows)-Counter(projected)
        check(not any(differences(observed)), ("erased callback mismatch",mode,case,differences(observed)))
        missing, extra = differences(swapped(observed))
        check(sum(missing.values())==sum(extra.values())==2, ("accepted exchanged parents",mode,case))
        optimized = LLVM(folder/"optimized.ll").pointers(generic.values())
        # LLVM may fold identical raw and non-raw callbacks. Require the exact
        # parent and ABI for every surviving symbol, including merged pointers.
        group = {e["pointer"]:(e["parent"],e["byte"]) for e in edges}
        # All three stream parents inline into client::main, while collect
        # survives as two separate functions in the pinned optimized build.
        callers = Counter(("client::main" if case == "multi" else caller, t, *group[p])
                          for caller,t,p in projected)
        def optimized_edges(rows):
            return Counter((caller,t,*group[p]) for caller,t,p in rows)
        check(optimized_edges(optimized)==callers, ("optimized pointers",case,mode))
        if case=="novel":
            check(optimized_edges(swapped(optimized))!=callers, ("optimized swap",mode))
        actual[mode] = dict(pointers=observed,optimized=optimized,distinct=len({p for _,_,p in optimized}),
            optimized_swapped_parent="rejected" if case=="novel" else "inlined into client::main",
            swapped_parent=dict(rejected=True,missing=sorted(missing),extra=sorted(extra)))
    check(actual["typed"]==actual["resolved"], ("different callback bindings",case))
    right = items["typed"]
    return dict(parents=parents,stock_lexer=matched,bindings=edges,erased=actual,
                stock_rows=len(keys),erased_rows=len(right),shared=sorted(keys&right),
                stock_only=sorted(keys-right),erased_only=sorted(right-keys))


def run(root):
    root = Path(root).resolve()
    controls = read(root/"results.json")
    rustc = str(BASE.parent/"runs/control/rust/build/host/stage1/bin/rustc")
    check(not any(k.startswith("RUSTC_GPU_") for k in os.environ), "unexpected GPU override")
    out = Path(tempfile.mkdtemp(prefix="instances-",dir=root))
    info, names, derive = local(root,out,rustc,controls)
    builds = consumers(root,out,rustc,controls)
    generic = info["publications"]["typed"]["generic"]
    clients = {case:consumer_graph(out,case,names,derive,generic) for case in CASES}
    summary = dict(local_stock_lexer=len(info["stock_lexer"]),local_external=len(info["stock_external"]),
                   local_private=len(info["publications"]["typed"]["private"]),
                   exact_mono_parity=all(not r["stock_only"] and not r["erased_only"] for r in clients.values()),
                   clients={case:dict(stock=r["stock_rows"],erased=r["erased_rows"],
                       stock_lexer=len(r["stock_lexer"]),shared=len(r["shared"]),parents=len(r["parents"]),
                       callback_bindings=len(r["bindings"]),optimized_pointers=r["erased"]["typed"]["distinct"],
                       swaps_rejected=sum(d["swapped_parent"]["rejected"] for d in r["erased"].values()))
                       for case,r in clients.items()})
    result = dict(directory=str(out),local=info,builds=builds,clients=clients,summary=summary,
        limits=["Stock local mono items and private GPU definitions are different inventories.",
                "The callback projection follows explicit IR calls and function pointers before LLVM passes.",
                "Optimized code may share pointers across raw and non-raw callbacks of one ABI and parent.",
                "External dependency instances are retained as keys without a full transitive call graph."])
    (out/"report.json").write_text(json.dumps(result,indent=2)+"\n")
    return result


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    report = run(parser.parse_args().root)
    print(json.dumps(dict(directory=report["directory"],**report["summary"]),indent=2))
