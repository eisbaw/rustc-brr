"""TASK-087. Import GPU6 and GPU7 archives in upstream stage 1 on GX10."""
import json
from pathlib import Path
import random
import re
from statistics import median
import struct
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "whole-cargo"))
from graph import SELECTED, WITNESSES, check, control, fingerprint, member, receipts, require, sha
from graph import text_symbols, unique_root
from check_instances import mono, symbols
from probe import require_trap

XID, LEXER = SELECTED
STOCK, FORK = control.RUSTC, control.CANDIDATE_RUSTC
PIN = control.PIN[:9]
EXPECTED = """Ident 3
true true
0..2 Ok('Ω')
2..6 Ok('A')
6..15 Ok('🦀')
15..17 Err(InvalidEscape)
""".encode()


def write(path, data):
    path.write_text(json.dumps(data, indent=2, default=str) + "\n")


def invoke(folder, cmd, env, reject=None):
    selected = {k: v for k, v in env.items() if k.startswith(("GPU_", "RUSTC_GPU_"))}
    write(folder / "command.json", dict(command=cmd, extra=selected))
    ns = check.run(folder, cmd, env=env, reject=reject)
    log = (folder / "stderr").read_text()
    require("internal compiler error" not in log, log[-1000:])
    return ns, log


def library(root, name, source, mode, *, fault=None):
    folder = root / name
    folder.mkdir()
    stock = mode in ("stock", "stock-inventory")
    selected = not stock and mode != "disabled"
    captured = mode == "capture" or fault is not None
    archive = folder / f"lib{name}.rlib"
    cmd = [STOCK if stock else FORK, "--edition=2015" if name == XID else "--edition=2018",
           "--crate-name", name, "--crate-type=lib", "--emit=dep-info,metadata,link",
           "-O", "-Cembed-bitcode=no", "-Ccodegen-units=16", "-Cstrip=debuginfo",
           "--out-dir", folder, "--cap-lints", "allow", source]
    if name == XID:
        cmd.extend(["--cfg", 'feature="default"'])
    else:
        cmd.extend(["--extern", f"unicode_xid={root / XID}/libunicode_xid.rmeta"])
    if mode in ("stock-inventory", "capture", "oracle"):
        cmd.append("-Zprint-mono-items=yes")
    if mode == "capture":
        cmd.append("-Ztime-passes")
    if mode == "oracle":
        cmd.extend(["-Cno-prepopulate-passes", "-Zinline-llvm=no"])
    env = check.env_for(folder)
    if selected:
        backend = "llvm" if mode in ("oracle", "llvm") else check.WORKER
        env = check.env_for(folder, name, check.capture(folder) if captured else backend)
        env["RUSTC_GPU_INSTANCES"] = "1"
        if name == LEXER:
            env["RUSTC_GPU_WIDE"] = name
        if mode != "default":
            env["RUSTC_GPU_SOURCE_ABI"] = "invalid" if fault == "pin" else PIN
            cmd.extend(["--sysroot", FORK.parents[1] if fault == "sysroot" else control.SYSROOT])
    error = {"pin": "GPU source ABI requires", "sysroot": "E0514"}.get(fault)
    ns, log = invoke(folder, cmd, env, error)
    if error:
        require(not (folder / "request").exists() and not archive.exists()
                and not archive.with_suffix(".rmeta").exists(), (fault, folder))
        return dict(error=error, wall_ns=ns)
    require(archive.exists() and archive.with_suffix(".rmeta").exists(), folder)
    row = dict(wall_ns=ns, sha256=sha(archive.read_bytes()), bytes=archive.stat().st_size)
    gpu = mode in ("gpu", "capture", "default")
    receipt = receipts(log, (name,) if gpu else ())
    if gpu:
        obj = member(archive)
        require(fingerprint(obj) == receipt[name]["object"] and "LLVM_passes" not in log, folder)
        row.update(elf=sha(obj), elf_bytes=len(obj), request=receipt[name]["request"])
    if selected and mode != "default":
        dep_info = (folder / (name + ".d")).read_text()
        require(f"# env-dep:RUSTC_GPU_SOURCE_ABI={PIN}" in dep_info.splitlines(), dep_info[-1200:])
    return row


def client(root, mode):
    folder = root / "caller"
    folder.mkdir()
    binary = folder / "client"
    cmd = [FORK if mode == "disabled" else STOCK, HERE / "client.rs", "--edition=2021", "-O",
           "-o", binary]
    for name in SELECTED:
        cmd.extend(["--extern", f"{name}={root / name}/lib{name}.rlib", "-L", root / name])
    if mode == "capture":
        cmd.append("-Zprint-mono-items=yes")
    ns, _ = invoke(folder, cmd, check.env_for(folder), "E0514" if mode == "default" else None)
    if mode == "default":
        require(not binary.exists(), "incompatible archives produced executable")
        return dict(error="E0514", wall_ns=ns)
    start = time.monotonic_ns()
    run = subprocess.run([binary], check=True, capture_output=True, timeout=30)
    elapsed = time.monotonic_ns() - start
    (folder / "output").write_bytes(run.stdout)
    require(run.stdout == EXPECTED, (mode, run.stdout))
    return dict(wall_ns=ns, runtime_ns=elapsed, bytes=binary.stat().st_size,
                output=sha(run.stdout), binary=sha(binary.read_bytes()))


def compile_pair(root, sources, mode):
    root.mkdir()
    row = {name: library(root, name, sources[name], mode) for name in SELECTED}
    if mode not in ("oracle", "stock-inventory"):
        row["client"] = client(root, mode)
        row["process_sum_ns"] = sum(d["wall_ns"] for d in row.values())
    return row


def dependency_controls(root, mode):
    """Run after both library() calls. Only the tested crate is a direct dependency."""
    require(mode in ("default", "gpu"), mode)
    clients = {
        XID: ("""fn main() {
    println!("{}", unicode_xid::UnicodeXID::is_xid_start(std::hint::black_box('Ω')));
}
""", b"true\n"),
        LEXER: ("""fn main() {
    let token = rustc_lexer::first_token(std::hint::black_box("Ω0 foo"));
    println!("{:?} {}", token.kind, token.len);
}
""", b"Ident 3\n"),
    }
    results = {}
    for name, (source, expected) in clients.items():
        folder = root / f"caller-{name}"
        folder.mkdir()
        src, binary = folder / "client.rs", folder / "client"
        src.write_text(source)
        archive = root / name / f"lib{name}.rlib"
        cmd = [STOCK, src, "--edition=2021", "-O", "--error-format=json",
               "--extern", f"{name}={archive}", "-o", binary]
        if name == LEXER:
            cmd.extend(["-L", f"dependency={root / XID}"])
        error = "E0514" if mode == "default" else None
        ns, log = invoke(folder, cmd, check.env_for(folder), error)
        row = results[name] = dict(wall_ns=ns, source=sha(src.read_bytes()), archive=sha(archive.read_bytes()))
        if error:
            diagnostics = [d for d in map(json.loads, log.splitlines())
                           if d.get("level") == "error" and d.get("code")]
            require(not binary.exists() and diagnostics and all(
                d["code"]["code"] == error and d["message"].startswith(f"found crate `{name}` ")
                for d in diagnostics), (name, log[-2000:]))
            row.update(error=error, message=diagnostics[0]["message"])
        else:
            run = subprocess.run([binary], check=True, capture_output=True, timeout=30)
            (folder / "output").write_bytes(run.stdout)
            require(run.stdout == expected, (name, run.stdout))
            row.update(output=run.stdout.decode(), binary=sha(binary.read_bytes()))
    return results


def verify(root, name):
    folder = root / "capture" / name
    archive = folder / f"lib{name}.rlib"
    oracle = root / "oracle" / name / archive.name
    stock = root / "stock-inventory" / name / archive.name
    obj = member(archive)
    require(obj == (folder / "reply").read_bytes()[:-16], f"{name}: wrong native member")
    (folder / "result.o").write_bytes(obj)
    definitions = symbols(folder / "result.o")
    require(definitions == symbols(oracle) and mono(archive) == mono(oracle)
            and len(definitions) == len(mono(archive)), (name, definitions ^ symbols(oracle)))
    request = (folder / "request").read_bytes()
    magic, words, count = struct.unpack_from("<4sII", request)
    require(magic == (b"GPU6" if name == XID else b"GPU7") and words * 4 == len(request), name)
    functions = sum(struct.unpack_from("<I", request, 24 + i * 48)[0] == 1 for i in range(count))
    log = (folder / "stderr").read_text()
    receipt = receipts(log, (name,))[name]
    require(fingerprint(request) == receipt["request"], receipt)
    line, = [line for line in log.splitlines() if line.startswith("GPU whole ")]
    metrics = dict(t.split("=") for t in line.split()[2:])
    require(int(metrics["items"]) == count and int(metrics["upload"]) == len(request)
            and functions == (12 if name == XID else 86), metrics)
    host = [s for s in log.splitlines() if re.search(
            r"GPU wide|GPU instances|type_check_crate|MIR_checking|monomorphization|partition_and|"
            r"generate_crate_metadata|link_rlib|gpu_worker|gpu_pack", s)]
    flags = dict(early=True, memory=True, instances=True) if name == XID else dict(wide=True)
    profile = check.profile(folder, metrics, **flags)
    return dict(stock=mono(stock), matched=mono(oracle), definitions=sorted(definitions),
                request=sha(request), functions=functions, host=host, metrics=metrics, device=profile)


def witness(root, records):
    folder = root / "capture/caller"
    binary = folder / "client"
    linked = text_symbols(binary)
    hits = []
    for name, functions in WITNESSES.items():
        for fn in functions:
            symbol = unique_root(records[name]["definitions"], linked, name, fn)
            hits.append(require_trap(binary, folder / ("trap-" + fn), symbol))
    item, = [s for s in mono(binary) if s.startswith("MONO_ITEM fn rustc_lexer::unescape::unescape_str::<")]
    generic, = [s for s in linked if "12unescape_str" in s and LEXER in s]
    require(generic not in records[LEXER]["definitions"], "specialization attributed to the library")
    return dict(device=hits, downstream=item, specialization=require_trap(binary, folder / "trap-local", generic))


def main():
    # begin compares the recorded stage 1 sysroot digests, fork and worker.
    root = check.begin("stock-whole-")
    identity = json.loads((root / "identity.json").read_text())
    require(Path(identity["sysroot"]).resolve() == control.SYSROOT.resolve(), "stock sysroot path")
    sources = {XID: check.unicode_source("unicode-xid", "0.2.6"),
               LEXER: check.unicode_source("rustc_lexer", "0.1.0")}
    results = dict(sources={name: sha(src.read_bytes()) for name, src in sources.items()})
    for fault in ("pin", "sysroot"):
        out = root / fault
        out.mkdir()
        results[fault] = library(out, XID, sources[XID], "gpu", fault=fault)
    for mode in ("default", "stock-inventory", "oracle", "capture"):
        results[mode] = compile_pair(root / mode, sources, mode)
    records = results["records"] = {name: verify(root, name) for name in SELECTED}
    results["traps"] = witness(root, records)
    write(root / "proof.json", results)
    rng = random.Random(87)
    rounds = results["rounds"] = []
    modes = ["stock", "disabled", "llvm", "gpu"]
    for i in range(4):
        order = rng.sample(modes, len(modes))
        row = {mode: compile_pair(root / f"{i}-{mode}", sources, mode) for mode in order}
        for name in SELECTED:
            for field in ("elf", "request"):
                require(row["gpu"][name][field] == results["capture"][name][field], (i, name, field))
        rounds.append(row)
        write(root / "timing.json", rounds)
    results["dependency_controls"] = {
        "default": dependency_controls(root / "default", "default"),
        "gpu": dependency_controls(root / "0-gpu", "gpu"),
    }
    results["medians_ns"] = {mode: {unit: median(r[mode][unit]["wall_ns"] for r in rounds[1:])
                                  for unit in (*SELECTED, "client")} |
                            dict(total=median(r[mode]["process_sum_ns"] for r in rounds[1:]),
                                 runtime=median(r[mode]["client"]["runtime_ns"] for r in rounds[1:]))
                            for mode in modes}
    write(root / "results.json", results)
    print(results["medians_ns"], flush=True)


if __name__ == "__main__":
    main()
