"""Compilation, physical GPU dispatch and stock Rust consumer checks for SRC2."""
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
HIR = HERE.parent / "whole-hir"
sys.path[:0] = [str(HIR), str(HERE.parent / "whole-instances")]
import check_hir as model
import check
from check import RUSTC, WORKER, control, require, sha
import harden
import probe
from check_memory import member


def build(root, label, src, *, mode="gpu", metadata=False, record=False, trace=False,
          stale=None, extra=(), error=None, sysroot=control.SYSROOT, emit=None, types=False):
    out = root / label
    out.mkdir()
    target = out / "libwarehouse.rlib"
    rmeta = out / "libwarehouse.rmeta"
    depinfo = out / "warehouse.d"
    env = check.env_for(out)
    compiler = control.RUSTC if mode == "stock" else RUSTC
    gpu = mode in ("gpu", "native")
    worker = check.capture(out, stale) if record or stale else WORKER
    if gpu:
        if types:
            env["RUSTC_GPU_SOURCE_TYPES"] = "1"
        env.update(RUSTC_GPU_BACKEND=str(worker), RUSTC_GPU_SOURCE_RLIB="warehouse",
                   RUSTC_GPU_REQUIRE_SOURCE_RLIB="1")
    if mode == "trip":
        env.update(RUSTC_GPU_REQUIRE_SOURCE_RLIB="1")
    emit = emit or ("dep-info,metadata" if metadata else "dep-info,metadata,link")
    cmd = [compiler, src, *model.FLAGS, "--out-dir", out, "--emit=" + emit]
    if mode == "gpu":
        env["RUSTC_GPU_SOURCE_ABI"] = control.PIN[:9]
        cmd += ["--sysroot", sysroot]
    if trace:
        cmd = ["strace", "-f", "-s", "512", "-e", "trace=execve", "-o", out / "exec",
               *cmd, f"-Zself-profile={out}"]
    cmd.extend(extra)
    (out/"cmd.json").write_text(json.dumps(list(map(str, cmd))))
    start = time.monotonic_ns()
    run = subprocess.run(cmd, capture_output=True, env=env, timeout=120)
    ns = time.monotonic_ns() - start
    (out/"stderr").write_bytes(run.stderr)
    log = run.stderr.decode()
    if error:
        require(run.returncode == 1 and error in log, (error, run.returncode, log[-1500:]))
        require(not any(p.exists() for p in (target, rmeta, depinfo)) and not list(out.glob("*.o")),
                f"partial publication in {out}")
        return out
    require(not run.returncode and target.exists() != metadata and rmeta.exists(), (out, log[-2000:]))
    require(log.count("GPU library scope=") == int(gpu), log)
    deps = depinfo.read_text()
    for path in [rmeta, depinfo] + ([] if metadata else [target]):
        require(f"{path}: {src}" in deps, deps)
    if gpu:
        inventory = "source_bodies=0 source_mir_keys=0" if types else "bodies=0 mir_keys=0"
        require(f"{inventory} linked={int(not metadata)}" in log, log)
        require(f"{worker}:" in deps and "env-dep:RUSTC_GPU_SOURCE_RLIB=warehouse" in deps
                and f"env-dep:RUSTC_GPU_BACKEND={worker}" in deps, deps)
    return (rmeta if metadata else target), ns


def receipt(out, source, magic=b"SRC2"):
    src = source.read_bytes()
    req = (out/"request").read_bytes()
    reply = (out/"reply").read_bytes()
    scope = req[24:56]
    words = (56 + len(src) + 3)//4
    require(re.fullmatch(b"[0-9a-f]{32}", scope) and
            req == struct.pack("<4s5I", magic, words, len(src), 32, 0, 0) +
            scope + src.ljust(4*words-56, b"\0"), "host changed source or supplied facts")
    require(reply[-16:] == model.digest(req) + model.digest(reply[:-16]), "receipt mismatch")
    log = (out/"stderr").read_text()
    require(f"scope={scope.decode()} " in log and log.count("GPU receipt crate=warehouse ") == 1, log)
    return req, reply


def process_trace(out):
    paths = re.findall(r'execve\("([^"]+)"[^\n]*?= 0', (out/"exec").read_text())
    require(paths == [str(RUSTC), str(out/"record"), str(WORKER)], paths)
    subprocess.run([control.ROOT/"runs/measureme/target/release/crox", "--dir", out,
                    "--minimum-duration", "0"], cwd=out, check=True)
    data = json.loads((out/"chrome_profiler.json").read_text())
    events = {e["name"] for e in data if e["ph"] == "X"}
    blocked = {"parse_crate", "typeck_root", "mir_built", "mir_borrowck", "optimized_mir",
               "collect_and_partition_mono_items", "LLVM_module_codegen_emit_obj", "codegen_unit"}
    require({"gpu_worker", "write_crate_metadata"} <= events and not blocked & events, sorted(events))
    return dict(exec=paths, events=sorted(events), trace=sha((out/"chrome_profiler.json").read_bytes()))


def consumer(path, source, expected, *, compiler=control.RUSTC, symbols=None):
    out = path.parent
    isolated = out/"alone"
    isolated.mkdir()
    dep = isolated/path.name
    shutil.copyfile(path, dep)
    cmd = [compiler, source, "--edition=2021", "-O", "-Ccodegen-units=1", "--extern",
           f"subject={dep}", "--out-dir", out, "--crate-name=client"]
    if path.suffix == ".rmeta":
        check.run(out/"alone", [*cmd, "--emit=metadata"])
        return
    ns = check.run(out/"alone", [*cmd, "--emit=obj,link"])
    binary = out/"client"
    values = subprocess.check_output([binary], timeout=30)
    require(values == expected, f"wrong client output {path}")
    if symbols is not None:
        undef = [line.split()[-1] for line in control.output("nm", "-u", out/"client.o").splitlines()
                 if line.split()[-1].startswith("g32")]
        linked = [line.split()[-1] for line in control.output("nm", binary).splitlines()
                  if " T g32" in line]
        require(sorted(undef) == sorted(symbols) == sorted(linked), (len(undef), len(linked)))
    return dict(client_ns=ns, client_bytes=binary.stat().st_size, output=sha(values))


def compare(root, source, client, expected, exports, total):
    root.mkdir()
    metrics = {}
    for mode in ("stock", "disabled", "gpu", "native"):
        path, ns = build(root, mode, source, mode=mode)
        compiler = control.RUSTC if mode in ("stock", "gpu") else RUSTC
        symbols = None
        if mode in ("gpu", "native"):
            obj = path.parent/"member.o"
            obj.write_bytes(member(path))
            rows = control.output("readelf", "--wide", "-s", obj).splitlines()
            defs = [r.split()[-1] for r in rows if " FUNC " in r]
            symbols = [r.split()[-1] for r in rows if " FUNC " in r and " DEFAULT " in r]
            require(len(set(defs)) == len(defs) == total and len(symbols) == len(exports)
                    and {s[42:] for s in symbols} == set(exports), "wrong exports")
        metrics[mode] = dict(rustc_ns=ns, archive_bytes=path.stat().st_size,
                             **consumer(path, client, expected, compiler=compiler, symbols=symbols))
    capture, _ = build(root, "capture", source, record=True, trace=True)
    folder = capture.parent
    data, reply = receipt(folder, source)
    require(reply[:-16] == member(capture) == member(root/"gpu/libwarehouse.rlib"),
            "unexpected native member")
    trace = process_trace(folder)
    meta, _ = build(root, "meta", source, metadata=True, record=True, trace=True)
    require(receipt(meta.parent, source) == (data, reply), "metadata ABI changed")
    consumer(meta, client, expected)
    meta_trace = process_trace(meta.parent)
    (line,) = [row for row in (folder/"metrics").read_text().splitlines() if row.startswith("GPU whole ")]
    info = dict(pair.split("=") for pair in line.split()[2:])
    require(int(info["upload"]) == len(data), line)
    profile = check.profile(folder, info, early=True, memory=True, source=True)
    binary = root/"gpu/client"
    name = next(s.split()[-1] for s in control.output("nm", binary).splitlines()
                if " T g32" in s and s.split()[-1][42:] == exports[0])
    trap = probe.require_trap(binary, root/"trap", name)
    probe.patch(binary, root/"zero", name, trap=False)
    wrong = subprocess.check_output([root/"zero"], timeout=30)
    count = sum(x != y for x, y in zip(expected.splitlines(), wrong.splitlines()))
    require(count > 0, "wrong-result mutation went undetected")
    return dict(exports=len(exports), cases=len(expected.splitlines()), source=sha(source.read_bytes()),
                request=sha(data), elf=sha(reply[:-16]), metadata=sha(meta.read_bytes()), metrics=metrics,
                trace=trace, meta_trace=meta_trace, profile=profile, trap=trap, mutation=count,
                gpu_log=(root/"gpu/stderr").read_text(), sanitizers=harden.replay(folder, data, reply))


def negatives(root, source, capture):
    root.mkdir()
    raw, reply = receipt(capture, source)
    original = source.read_bytes()
    edited = root/"warehouse.rs"
    edited.write_bytes(original.replace(b"fixed = 9;", b"fixed = 13;"))
    invalid = root/"broken.rs"
    invalid.write_text("pub fn faulty(x: u64) -> bool { x }")
    bad = root/"bad-abi"
    elf = bytearray(reply[:-16])
    start = elf.index(b"_simulate\0") + len(b"_simulate\0")
    require(elf[start + 10] == ord("6"), "unexpected &mut u64 type tag")
    elf[start + 10] = ord("5")
    bad.write_bytes(elf + model.digest(raw) + model.digest(elf))
    other_meta = root/"stale-scope"
    elf = bytearray(reply[:-16])
    elf[elf.index(raw[24:56])] = ord("x")
    other_meta.write_bytes(elf + model.digest(raw) + model.digest(elf))
    for metadata in (False, True):
        group = root/("metadata" if metadata else "combined")
        group.mkdir()
        def fail(label, error, src=source, **options):
            return build(group, label, src, metadata=metadata, error=error, **options)
        fail("bad-abi", "invalid device interface", stale=bad)
        fail("wrong-symbol", "stale device namespace", stale=other_meta)
        fail("old-body", "wrong whole crate response", edited, stale=capture/"reply")
        fail("old-cfg", "wrong whole crate response", extra=["--cfg=changed"], stale=capture/"reply")
        fail("old-profile", "wrong whole crate response",
             extra=["-Ccodegen-units=2"], stale=capture/"reply")
        fail("old-id", "wrong whole crate response", extra=["-Cmetadata=alternate"], stale=capture/"reply")
        fail("metadata-hash", "requires native", extra=["-Zmetadata-crate-hash=no"])
        fail("trip", "CPU crate parsing forbidden", mode="trip")
        broken = fail("broken", "device rejected", invalid, record=True)
        require((broken/"reply").read_bytes()[:4] == b"HIR!", "not a device diagnostic")
        fail("alias", "aliased output", emit=f"dep-info={edited},metadata" + ("" if metadata else ",link"),
             src=edited, stale=None)
        require(edited.read_bytes() == original.replace(b"fixed = 9;", b"fixed = 13;"), "alias overwrite")
        unnamed = group/"unnamed"
        unnamed.mkdir()
        env = check.env_for(unnamed)
        env.update(RUSTC_GPU_BACKEND="/bin/false", RUSTC_GPU_SOURCE_RLIB="warehouse")
        check.run(unnamed, [RUSTC, edited, *(s for s in model.FLAGS if not s.startswith("--crate-name")),
                            "--emit=metadata" if metadata else "--emit=metadata,link",
                            "--out-dir", unnamed], env=env, reject="requires an explicit --crate-name")
        require(not list(unnamed.glob("libwarehouse.*")), "unnamed CPU fallback")
    for flag in ["--print=cfg", "--print=crate-name", "-Zlink-only", "-Zno-link"]:
        build(root, flag.split("=")[-1], source, extra=[flag], error="unsupported source rlib query")
    build(root, "crate-cfg", source, extra=["-Zcrate-attr=cfg(any())"], error="requires native")
    build(root, "bad-sysroot", source, sysroot=RUSTC.parents[1], error="incompatible version")
    alias = root/"alias.json"
    alias.write_text(control.output(RUSTC, "-Zunstable-options", "--print=target-spec-json"))
    build(root, "target-alias", source, extra=["-Zunstable-options", f"--target={alias}"],
          error="requires the builtin")
    # Plant a hardlink at the actual child-specific temporary path before publication.
    tmp = root/"tmp"
    tmp.mkdir()
    worker = check.capture(tmp)
    worker.write_text(worker.read_text().replace("data = sys.stdin.buffer.read()",
        'import os\n(root/f"warehouse.resident_gpu.rcgu.whole-{os.getppid()}.tmp").hardlink_to('
        + repr(str(edited))+')\ndata = sys.stdin.buffer.read()'))
    env = check.env_for(tmp)
    env.update(RUSTC_GPU_BACKEND=str(worker), RUSTC_GPU_SOURCE_RLIB="warehouse")
    check.run(tmp, [RUSTC, edited, *model.FLAGS, "--emit=dep-info,metadata,link",
                    "--out-dir", tmp], env=env, reject="cannot create GPU object")
    require(not list(tmp.glob("libwarehouse.*")) and not (tmp/"warehouse.d").exists()
            and edited.read_bytes() == original.replace(b"fixed = 9;", b"fixed = 13;"), "temp alias")
    return edited


def import_checks(root, source, edited, client, capture):
    root.mkdir()
    old = capture/"libwarehouse.rlib"
    renamed, _ = build(root, "renamed", edited, extra=["-Cmetadata=alternate"])
    consumer(renamed, client, model.inventory(13))
    newer, _ = build(root, "newer", edited)
    consumer(newer, client, model.inventory(13))
    stock, _ = build(root, "stock", source, mode="stock")
    src = root/"test.rs"
    for label, expr, code in [
        ("type", "subject::requested(3u32,1,true)", "E0308"),
        ("arity", "subject::requested(1,2)", "E0061"),
        ("mut", "subject::simulate(&1,1,1)", "E0308"),
        ("width", "subject::projection(&1,2u64,1)", "E0308"),
        ("private", "subject::minimum(1,2)", "minimum"),
        ("alias", "let mut n=1; subject::simulate(&mut n, n, 8)", "E0503"),
    ]:
        src.write_text("fn main(){ "+expr+"; }")
        for path in [stock, old, capture/"libwarehouse.rmeta"]:
            out = root/f"{label}-{path.parent.name}-{path.suffix}"
            out.mkdir()
            check.run(out, [control.RUSTC, src, "--edition=2021", "--emit=metadata",
                            "--out-dir", out, "--extern", f"subject={path}"], reject=code)
    src.write_text("""
fn main() {
    let a: fn(u64,u64,bool)->u64 = old::requested;
    assert_eq!((a(0,0,true), new::requested(0,0,true)), (9,13));
}
""")
    check.run(root, [control.RUSTC, src, "--edition=2021", "--out-dir", root,
                     "--extern", f"old={old}", "--extern", f"new={renamed}"])
    subprocess.run([root/"test"], check=True, timeout=10)
    mixed = root/"mixed"
    mixed.mkdir()
    # Force the old interface into an ordinary caller object. A rustc link with
    # only an explicit .rmeta would reject even the valid pair before invoking ld.
    src.write_text("#[no_mangle] pub fn query() -> u64 { subject::requested(0,0,true) }")
    caller = mixed/"caller.o"
    check.run(mixed, [control.RUSTC, src, "--edition=2021", "-O", "-Cpanic=abort",
                      "--crate-type=rlib", "--emit=obj", "-o", caller,
                      "--extern", f"subject={capture/'libwarehouse.rmeta'}"])
    (required,) = [row.split()[-1] for row in control.output("nm", "-u", caller).splitlines()
                   if row.endswith("_requested")]
    ld = ["ld", "-e", "query", "--no-undefined", caller]
    check.run(mixed, [*ld, old, "-o", mixed/"valid.elf"])
    check.run(mixed, [*ld, newer, "-o", mixed/"invalid.elf"], reject=required)
    require(not (mixed/"invalid.elf").exists(), "mixed metadata accepted")


def main():
    root = check.begin("source-rlib-")
    src, client = HIR/"inventory.rs", HIR/"client.rs"
    inventory = compare(root/"inventory", src, client, model.inventory(),
                        ["simulate", "projection", "cycle", "requested"], 7)
    capture = root/"inventory/capture"
    edited = negatives(root/"reject", src, capture)
    import_checks(root/"clients", src, edited, client, capture)
    src, client, values = model.scale(root)
    models = compare(root/"models", src, client, values, [f"model_{i}" for i in range(512)], 512)
    (root/"result.json").write_text(json.dumps(dict(inventory=inventory, models=models), indent=2))
    print("verified SRC2 inputs, interfaces, ELF, metadata, negative controls and native clients", root)


if __name__ == "__main__":
    main()
