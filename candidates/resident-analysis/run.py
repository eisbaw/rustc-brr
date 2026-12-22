"""GX10. Generate fresh QIN2 files independently of each stock comparison."""
import collections
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

import oracle

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("query", HERE.parent / "query-input/run.py")
query = importlib.util.module_from_spec(spec)
spec.loader.exec_module(query)
invoke, require = query.invoke, query.require
STOCK, DEV = query.control.RUSTC, query.DEV
FLAGS = ["--edition=2018", "-O", "-Ccodegen-units=1", "-Cpanic=abort",
         "-Cembed-bitcode=no", "--cap-lints=allow"]
SHARED_OBJECTS = ("whitespace", "mode", "identifier", "scalar", "transfers")


def invalid_moves(root):
    """Keep the original E0382 witness and probe each branch independently."""
    examples = {
        "move_twice": "pub fn consume(x: State)->bool { let a=x; let b=x; match b { State::A => true, State::B=>false } }",
        "move_then": "fn f(x: State, flag: bool)->bool { let a=if flag { take(x) } else { false }; take(x) }",
        "move_else": "fn f(x: State, flag: bool)->bool { let a=if flag { false } else { take(x) }; take(x) }",
        "move_before_then": "fn f(x: State, flag: bool)->bool { let a=x; if flag { take(x) } else { true } }",
        "move_before_else": "fn f(x: State, flag: bool)->bool { let a=x; if flag { true } else { take(x) } }",
        "move_both": "fn f(x: State, flag: bool)->bool { let a=x; if flag { take(x) } else { take(x) } }",
        "move_match": "fn f(x: State)->bool { let a=take(x); match x { State::A => true, State::B=>false } }",
        "move_capture": ("fn f(x: State)->bool { let check=move || match x { State::A => true, State::B=>false };"
                         " let a=check(); take(x) }"),
    }
    for name, body in examples.items():
        path = root / f"{name}.rs"
        helper = " fn take(x: State)->bool { true }" if "take(" in body else ""
        path.write_text("enum State { A, B } " + body + helper)
        yield name, path


def external(folder):
    if folder.name in ("rustc_lexer", "identifier"):
        return {"RUSTC_GPU_QUERY_IMPORT": "unicode_xid"}
    return {}


def provider_trace(folder, dev, forbidden):
    raw = folder / "trace.qin"
    invoke(folder, "providers", [*dev, "-o", forbidden, f"-Zself-profile={folder}",
           "-Zself-profile-events=query-provider,query-keys"],
           RUSTC_GPU_QUERY_INPUT=raw, RUSTC_GPU_QUERY_SYNTAX="1", **external(folder))
    require(raw.read_bytes() == (folder / "input.qin").read_bytes() and not forbidden.exists(),
            "trace output disagrees")
    subprocess.run([query.CROX, "--minimum-duration", "0", "--dir", folder], cwd=folder, check=True)
    trace = json.loads((folder / "chrome_profiler.json").read_text())
    queries = collections.Counter(q["name"] for q in trace if q["cat"] == "Query")
    require(queries["hir_crate_items"] and not queries.keys() & query.FORBIDDEN,
            f"unexpected trace {queries}")
    deps = [q["args"]["arg0"] for q in trace
            if q["name"] in ("fn_sig", "generics_of", "type_of")]
    require(all(key.startswith(("std::", "core::", "alloc::", "unicode_xid::")) for key in deps),
            f"unexpected signature or type query: {deps}")
    (folder / "declarations.json").write_text(json.dumps(deps, indent=2))
    (folder / "providers.json").write_text(json.dumps(queries, indent=2))


def check_imports(folder, dev):
    table = (folder / "gpu.out").read_text()
    imports = [row.split()[-1] for row in table.splitlines() if row.startswith("external ")]
    invoke(folder, "relocs", ["readelf", "-rW", folder / "gpu.o"])
    linked = re.findall(r"R_AARCH64_CALL26\s+\w+\s+(\S+)", (folder / "relocs.out").read_text())
    require(len(imports) == 2 and sorted(linked) == sorted(imports), f"external linkage {linked}, {imports}")
    missing = folder / "missing.qin"
    forbidden = folder / "never.o"
    invoke(folder, "omit", [*dev, "-o", forbidden],
           RUSTC_GPU_QUERY_INPUT=missing, RUSTC_GPU_QUERY_SYNTAX="1")
    invoke(folder, "no-import", [folder.parent / "worker", "gpu", missing,
           folder / "no-import.facts", forbidden], fail="no object")
    require("error=7 " in (folder / "no-import.out").read_text() and not forbidden.exists(),
            "call accepted without imported declarations")


def inputs(root, *, typed=False, additional=()):
    lexer = query.unicode_source("rustc_lexer", "0.1.0")
    src = lexer.read_text()
    start = src.index("pub fn is_whitespace(")
    white = root / "whitespace.rs"
    white.write_text(src[start:src.index("\n}", start) + 2] + "\n")
    identifier = root / "identifier.rs"
    start = src.index("pub fn is_id_start(")
    end = src.index("\n}", src.index("pub fn is_id_continue("))
    identifier.write_text(src[start:end + 2] + "\n")
    unescape = lexer.with_name("unescape.rs").read_text()
    mode = root / "mode.rs"
    mode.write_text(unescape[unescape.index("pub enum Mode"):unescape.index("fn scan_escape(")])
    wrong = root / "mismatch.rs"
    wrong.write_text("pub fn mismatch(x: u64) -> u32 { x }\n")
    deps = []
    for tag, compiler in [("stock", STOCK), ("dev", DEV)]:
        path = root / f"libunicode_xid_{tag}.rlib"
        # Force externally callable definitions for the candidate dependency.
        # Both dependency bodies are compiled by LLVM before the timed region.
        selected = dict(RUSTC_GPU_WHOLE="unicode_xid", RUSTC_GPU_INSTANCES="1",
                        RUSTC_GPU_BACKEND="llvm") if tag == "dev" else {}
        invoke(root, tag, [compiler, "--edition=2015", "--crate-type=lib", "--crate-name=unicode_xid",
               "-O", "-Cembed-bitcode=no", "-Ccodegen-units=1", "-Cpanic=abort",
               "--cfg", 'feature="default"', "-o", path, query.unicode_source("unicode-xid", "0.2.6")],
               **selected)
        deps.append(["--extern", f"unicode_xid={path}"])
    for name, source in [("rustc_lexer", lexer), ("whitespace", white), ("mode", mode),
                         ("identifier", identifier),
                         ("scalar", HERE / "scalar.rs"), ("overlap", HERE / "overlap.rs"),
                         ("mismatch", wrong), ("explicit", HERE / "explicit.rs"),
                         ("generic", HERE.parent / "query-input/generic.rs"),
                         ("transfers", HERE / "transfers.rs"), *invalid_moves(root), *additional]:
        folder = root / name
        folder.mkdir()
        common = [*FLAGS, "--crate-name", name, "--crate-type=rlib", source]
        stock, dev = ([rustc, *common, *(dep if external(folder) else [])]
                      for rustc, dep in zip([STOCK, DEV], deps, strict=True))
        forbidden = folder / "forbidden.rlib"
        raw = folder / "input.qin"
        extra = {"RUSTC_GPU_QUERY_TYPED": "1"} if typed else {}
        invalid = typed and name in ("mismatch", "explicit")
        _, wall = invoke(folder, "cut", [*dev, "-o", forbidden], fail="E0308" if invalid else None,
                         RUSTC_GPU_QUERY_INPUT=raw, RUSTC_GPU_QUERY_SYNTAX="1", **extra, **external(folder))
        require(not forbidden.exists(), "host object or metadata produced")
        if not typed and name in ("rustc_lexer", "scalar"):
            provider_trace(folder, dev, forbidden)
        if not typed and name == "scalar":
            fault = folder / "forbidden.qin"
            invoke(folder, "fault", [*dev, "-o", forbidden], fail="forbidden host query typeck_root",
                   RUSTC_GPU_QUERY_INPUT=fault, RUSTC_GPU_QUERY_SYNTAX="1", RUSTC_GPU_QUERY_FAULT="host")
            require(not fault.exists() and not forbidden.exists(), "tripwire output")
        expected = {"overlap": "E0499", "mismatch": "E0308", "explicit": "E0308"}.get(name)
        if name.startswith("move_"):
            expected = "E0382"
        _, control = invoke(folder, "pristine", [*stock, "-o", folder / f"lib{name}.rlib",
                            "--error-format=json"], fail=expected)
        if invalid:
            require(not raw.exists(), "image after typeck failure")
            print(name, "E0308 before handoff", flush=True)
            continue
        if not expected:
            invoke(folder, "object", [*stock, "--emit=obj", "-o", folder / "pristine.o"])
            invoke(folder, "thir", [*stock, "-Zunpretty=thir-tree"])
            invoke(folder, "mir", [*stock, "-Zunpretty=mir"])
        print(name, "cut_us", wall, "stock_us", control, "bytes", raw.stat().st_size,
              hashlib.sha256(raw.read_bytes()).hexdigest(), flush=True)
        yield name, dev


def measure(folder, cmd, success, *, typed=False):
    root = folder.parent
    pack = dict(RUSTC_GPU_QUERY_SYNTAX="1", **external(folder))
    if typed:
        pack["RUSTC_GPU_QUERY_TYPED"] = "1"
    cold = {}
    for mode in ["cpu", "gpu"]:
        first = folder / f"{mode}-cold.o"
        fresh = folder / f"{mode}-cold.qin"
        forbidden = folder / "forbidden.rlib"
        before = time.monotonic_ns()
        invoke(folder, mode + "-pack", [*cmd, "-o", forbidden], **pack, RUSTC_GPU_QUERY_INPUT=fresh)
        invoke(folder, mode + "-cold", [root / "worker", mode, fresh, first],
               fail=None if success else "no object")
        cold[mode + "_total_us"] = (time.monotonic_ns() - before) // 1000
        require(not forbidden.exists() and first.exists() == success, "cold publication status")
        require(fresh.read_bytes() == (folder / "input.qin").read_bytes(), "stale input")
        obj = folder / f"{mode}.o"
        invoke(folder, mode, [root / "worker", mode, fresh, folder / f"{mode}.facts", obj],
               fail=None if success else "no object")
        require(obj.exists() == success, "wrong publication status")
        if success:
            require(obj.read_bytes() == first.read_bytes(), "diagnostics changed object")
    for ext in (["facts", "facts.cfg"] if typed else ["facts"]) + (["o"] if success else []):
        require((folder / f"cpu.{ext}").read_bytes() == (folder / f"gpu.{ext}").read_bytes(), ext)
    return cold


def consumer(root):
    for mode in ["stock", "device"]:
        libs = []
        for name in SHARED_OBJECTS:
            if mode == "stock":
                libs.extend(["--extern", f"{name}={root/name}/lib{name}.rlib"])
            else:
                libs.append(f"-Clink-arg={root/name}/gpu.o")
        if mode == "stock":
            libs.extend(["-L", str(root)])
        else:
            libs.append(f"-Clink-arg={root}/libunicode_xid_dev.rlib")
        exe = root / mode
        invoke(root, f"build-{mode}", [STOCK, *FLAGS, HERE / "caller.rs", "--cfg", mode, *libs, "-o", exe])
        invoke(root, f"run-{mode}", [exe, root / f"{mode}.flags"])
    flags = (root / "stock.flags").read_bytes()
    require(len(flags) == 1_112_064 and flags == (root / "device.flags").read_bytes(), "identifier flags")
    require((root / "run-stock.out").read_bytes() == (root / "run-device.out").read_bytes(), "execution")
    print((root / "run-device.out").read_text())


if __name__ == "__main__":
    root = Path(tempfile.mkdtemp(prefix="resident-analysis-", dir=query.ROOT / "runs"))
    print(root, flush=True)
    invoke(root, "build", ["/usr/local/cuda/bin/nvcc", "-ccbin", "/usr/bin/g++", "-arch=sm_121",
        "-O3", "-std=c++17", HERE / "worker.cu", "-o", root / "worker"],
        PATH="/usr/local/cuda/bin:/usr/bin:/bin")
    report = {}
    for name, dev in inputs(root):
        folder = root / name
        success = name in SHARED_OBJECTS
        cold = measure(folder, dev, success)
        if name == "identifier":
            check_imports(folder, dev)
        report[name] = {**cold, **oracle.inspect(folder)}
        print(name, report[name], flush=True)
    consumer(root)
    (root / "results.json").write_text(json.dumps(report, indent=2))
