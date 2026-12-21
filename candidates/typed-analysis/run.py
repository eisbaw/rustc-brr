"""Compare guarded host typeck and a resident QIN3 worker against pristine rustc."""
import collections
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from verify import inspect_cfg

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "resident-analysis"
sys.path.insert(0, str(BASE))
spec = importlib.util.spec_from_file_location("resolved", BASE / "run.py")
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
query, oracle = base.query, base.oracle
invoke, require = base.invoke, base.require


def env(folder, path):
    return dict(RUSTC_GPU_QUERY_TYPED="1", RUSTC_GPU_QUERY_INPUT=path, **base.external(folder))


def tripwires(folder, cmd):
    never = folder / "forbidden.rlib"
    for fault, provider in [("mir", "mir_built"), ("loan", "mir_borrowck")]:
        denied = folder / f"{fault}.qin"
        invoke(folder, "fault-" + fault, [*cmd, "-o", never], fail="forbidden host query " + provider,
               RUSTC_GPU_QUERY_FAULT=fault, **env(folder, denied))
        require(not never.exists() and not denied.exists(), "publication after host query")
    raw = folder / "trace.qin"
    invoke(folder, "providers", [*cmd, "-o", never, f"-Zself-profile={folder}",
           "-Zself-profile-events=query-provider,query-keys"], **env(folder, raw))
    require(raw.read_bytes() == (folder / "input.qin").read_bytes() and not never.exists(), "trace output")
    subprocess.run([query.CROX, "--minimum-duration", "0", "--dir", folder], cwd=folder, check=True)
    trace = json.loads((folder / "chrome_profiler.json").read_text())
    providers = collections.Counter(q["name"] for q in trace if q["cat"] == "Query")
    (folder / "providers.json").write_text(json.dumps(providers, indent=2))
    forbidden = (query.FORBIDDEN - {"check_type_wf", "typeck_root", "region_scope_tree"}) | {
        "needs_drop_raw", "dropck_outlives", "mir_for_ctfe", "mir_const_qualif", "adt_drop_tys"}
    require(providers["typeck_root"] == 67 and not providers.keys() & forbidden,
            f"unexpected providers {providers}")


def cursor(root):
    source = query.unicode_source("rustc_lexer", "0.1.0").with_name("cursor.rs")
    src = source.read_text()
    start = src.index("    pub(crate) fn nth_char")
    end = src.index("    pub(crate) fn is_eof")
    reduction = src[:start] + src[end:src.index("    /// Moves to the next character.")]
    path = root / "views.rs"
    path.write_text("mod cursor {\n" + reduction + "}\n}\n")
    text = path.read_text()
    alternate = root / "alternate.rs"
    alternate.write_text(text.replace("Cursor", "SliceView").replace("mod cursor", "mod reader"))
    reordered = root / "reordered.rs"
    fields = "    initial_len: usize,\n    chars: Chars<'a>,"
    require(fields in text, "missing view fields")
    reordered.write_text(text.replace(fields, "    chars: Chars<'a>,\n    initial_len: usize,"))
    return [("views", path), ("alternate", alternate), ("reordered", reordered),
            ("branch", HERE / "branch.rs")], source


def compare(folder, cmd):
    name = folder.name
    success = name in ("whitespace", "mode", "identifier", "scalar", "views", "alternate", "branch")
    cold = base.measure(folder, cmd, success, typed=True)
    stats = inspect_cfg(folder, oracle, query.normalized)
    stats.update(oracle.inspect(folder, check_types=False))
    lines = (folder / "gpu.out").read_text()
    stats.update({k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", re.search("^flow .*", lines, re.M)[0])})
    stats["arena_bytes"] = int(re.search(r"arena_bytes (\d+)", lines)[1])
    if name == "rustc_lexer":
        require(stats["shared"] == 2159 and stats["built"] == 2190, "lexer scope coverage")
        require(stats["errors"].get(0) == 13, "lexer root coverage")
    if success:
        invoke(folder, "symbols", ["readelf", "-Ws", folder / "gpu.o"])
        stats["object_bytes"] = (folder / "gpu.o").stat().st_size
    return {**cold, **stats}


if __name__ == "__main__":
    root = Path(tempfile.mkdtemp(prefix="typed-analysis-", dir=query.ROOT / "runs"))
    print(root, flush=True)
    invoke(root, "build", ["/usr/local/cuda/bin/nvcc", "-ccbin", "/usr/bin/g++", "-arch=sm_121",
        "-O3", "-std=c++17", "-DTYPED_HIR", BASE / "worker.cu", "-o", root / "worker"],
        PATH="/usr/local/cuda/bin:/usr/bin:/bin")
    report = {}
    views, original = cursor(root)
    for name, dev in base.inputs(root, typed=True, additional=views):
        folder = root / name
        report[name] = compare(folder, dev)
        print(name, report[name], flush=True)
        if name == "rustc_lexer":
            tripwires(folder, dev)
    require((root / "views/gpu.o").read_bytes() == (root / "alternate/gpu.o").read_bytes(),
            "renaming a record changed code")
    base.consumer(root)
    for mode in ["stock", "device"]:
        exe = root / f"cursor-{mode}"
        extra = [f"-Clink-arg={root}/views/gpu.o", f"-Clink-arg={root}/branch/gpu.o"] if mode == "device" else []
        invoke(root, f"build-views-{mode}", [base.STOCK, *base.FLAGS, HERE / "caller.rs", "--cfg", mode,
               *extra, "-o", exe], CURSOR_RS=original)
        invoke(root, f"run-views-{mode}", [exe])
    require((root / "run-views-stock.out").read_bytes() == (root / "run-views-device.out").read_bytes(),
            "cursor execution")
    (root / "results.json").write_text(json.dumps(report, indent=2))
