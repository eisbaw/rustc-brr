#!/usr/bin/env python3
"""Cargo entry for the pinned LPB1 experiment. Publish only verified outputs."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import sys
import time

clock = time.monotonic_ns


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stamp(source):
    def one(path):
        h = 0xcbf29ce484222325
        for b in path.read_bytes():
            h = (h ^ b) * 0x100000001b3 % 2**64
        return f"{h:016x}"
    return "".join(one(source.with_name(n)) for n in ("lib.rs", "cursor.rs", "unescape.rs"))


class CompilerError(RuntimeError):
    def __init__(self, tag, diagnostics):
        self.diagnostics = diagnostics
        super().__init__(f"failed LPB1 {tag}")


def run(folder, row, tag, command, extra):
    start = clock()
    p = subprocess.run(command, env={**os.environ, **extra}, capture_output=True,
                       timeout=90, close_fds=False)
    row[tag] = dict(command=list(map(str, command)), extra=extra, elapsed_ns=clock()-start, code=p.returncode)
    (folder / (tag + ".out")).write_bytes(p.stdout)
    (folder / (tag + ".err")).write_bytes(p.stderr)
    if p.returncode:
        raise CompilerError(tag, p.stderr)
    return p


def export_env(config):
    if "inline_mir" in config:
        check(config.get("original_mir") is True and type(config["inline_mir"]) is bool,
              "invalid LRM1 policy")
    if config.get("original_mir"):
        extra = dict(RUSTC_GPU_INTERN="1", RUSTC_GPU_EXPORT="1")
        if config.get("inline_mir"):
            extra["RUSTC_GPU_INLINE_MIR"] = "1"
        return extra
    return {}


def publication(config, obj, qin, record):
    return dict(RUSTC_GPU_LIBRARY=config["policy"], RUSTC_GPU_SOURCE_RLIB="rustc_lexer",
                RUSTC_GPU_REQUIRE_SOURCE_RLIB="1", RUSTC_GPU_SOURCE_ABI=config["pin"],
                RUSTC_GPU_BACKEND=str(obj), RUSTC_GPU_ITERATOR_INPUT=str(qin),
                RUSTC_GPU_ITERATOR=str(record), **export_env(config))


def projection(cfg, qin):
    extra = dict(RUSTC_GPU_SOURCE_ABI=cfg["pin"], RUSTC_GPU_QUERY_IMPORT="unicode_xid",
                 RUSTC_GPU_QUERY_INPUT=str(qin))
    if cfg["policy"] == "typed":
        extra.update(RUSTC_GPU_QUERY_JOINT="1", RUSTC_GPU_QUERY_FAST="1")
    else:
        extra.update(RUSTC_GPU_QUERY_DECLS="1", RUSTC_GPU_QUERY_CANONICAL="1")
    return extra


def deliver(folder, cfg, args, row, *, execute=run, submit=None):
    src, = [Path(arg) for arg in args if arg.endswith(".rs")]
    check(src.resolve() == Path(cfg["lib"]).resolve(), src)
    dep, = [Path(a.split("=", 1)[1]).with_suffix(".rmeta") for a in args if a.startswith("unicode_xid=")]
    check(dep.name == cfg["dep"]["file"] and digest(dep) == cfg["dep"]["hash"], "stale dependency")
    record = folder / "stamp"
    record.write_text(stamp(src))
    typed = cfg["policy"] == "typed"
    flags = list(args)
    out = flags.index("--out-dir")+1
    dest = Path(flags[out])
    pre = folder / "projection"
    pre.mkdir()
    flags[out] = pre
    emit, = [a for a in args if a.startswith("--emit=")]
    check(set(emit[7:].split(",")) == {"dep-info", "metadata", "link"}, emit)
    flags[flags.index(emit)] = "--emit=metadata"
    qin, obj = folder / "input.qin", folder / "native.o"
    extra = projection(cfg, qin)
    execute(folder, row, "project", [cfg["fork"], *flags, "--sysroot", cfg["sysroot"]], extra)
    check(not any(pre.iterdir()), "unexpected host output")
    check(qin.read_bytes()[:4] == (b"QIN5" if typed else b"QIN4"), "wrong entry")
    if not typed:
        trailer = bytes.fromhex(cfg["trailer"])
        check(len(trailer) == 144 and trailer.startswith(b"LEX1"), "declarations")
        with qin.open("ab") as stream:
            stream.write(trailer)
    row["packet"] = digest(qin)
    row["accepted_ns"] = clock()
    nonce = cfg["policy"]
    if "inline_mir" in cfg:
        check(not submit and cfg.get("socket"), "LRM1 switch requires a resident worker")
        nonce += "@direct" if cfg["inline_mir"] else "@cleanup"
        row["worker_policy"] = nonce
    if submit:
        response = submit(folder, cfg, row)
        (folder / "worker.out").write_bytes(response)
    elif cfg.get("socket"):
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(45)
            s.connect(cfg["socket"])
            s.sendall(json.dumps([nonce, str(qin), str(obj), list(map(str, cfg["xid"]))]).encode()+b"\n")
            response = s.makefile("rb").readline()
        (folder / "worker.out").write_bytes(response)
    else:
        cmd = [cfg["worker"], *(["--typed"] if typed else []), qin, obj, "1"]
        response = run(folder, row, "compile", cmd, dict(LEXER_LOCKED="1")).stdout
    row["finished_ns"] = clock()
    result = row["worker"] = json.loads(response)
    check(not result["error"] and len(result["bodies"]) == 71 and
          obj.stat().st_size == result["output_bytes"], "incomplete module")
    if cfg.get("wrong"):
        shutil.copyfile(cfg["wrong"], obj)
    stage = folder / "stage"
    stage.mkdir()
    flags = list(args)
    flags[out] = stage
    extra = publication(cfg, obj, qin, record)
    if cfg.get("probe"):
        extra["RUSTC_GPU_ITERATOR_PROBE"] = cfg["probe"]
    command = [cfg["fork"], *flags, "-Zmetadata-crate-hash", "--sysroot", cfg["sysroot"]]
    result = execute(folder, row, "encode", command, extra)
    lib, = stage.glob("*.rlib")
    meta, = stage.glob("*.rmeta")
    deps, = stage.glob("*.d")
    listing = subprocess.check_output(["ar", "t", lib], text=True).splitlines()
    native, = [name for name in listing if name.endswith(".resident_gpu.rcgu.o")]
    row["members"] = listing
    member = subprocess.check_output(["ar", "p", lib, native])
    packet = obj.read_bytes()
    if cfg.get("original_mir"):
        # The fork validates the complete sealed packet, then archives only its ELF prefix.
        end, magic = struct.unpack_from("<I4s", packet, len(packet)-8)
        check(magic == b"LRM1" and end == len(member) and end < len(packet)-136,
              "invalid LRM1 export extent")
        check(b"GPU LRM1 admitted=35 scalar=9 allocations=53 " in result.stderr and
              b"phases=Initial,PostCleanup,Optimized required=0 promotions=0 " in result.stderr and
              b"GPU LRM1 native_only=[22, 26, 40, 45, 49, 61, 62, 67, 68]" in result.stderr,
              "missing original runtime MIR publication")
        row.update(elf_bytes=end, elf=hashlib.sha256(member).hexdigest())
        packet = packet[:end]
    check(member == packet and member.startswith(b"\x7fELF") and
          record.read_text() == stamp(src) and row["packet"] == digest(qin), "crossed publication")
    row.update(archive=digest(lib), metadata=digest(meta), object=digest(obj))
    deps.write_bytes(deps.read_bytes().replace(os.fsencode(stage), os.fsencode(dest)))
    for path in (lib, meta, deps):
        os.replace(path, dest / path.name)
    row["published_ns"] = clock()
    return result.stderr.replace(os.fsencode(stage), os.fsencode(dest))


def main(stock, *args):
    begin = clock()
    folder = Path(os.environ["LPB_ATTEMPT"])
    cfg = json.loads((folder / "config.json").read_text())
    check(cfg["stock"] == stock, stock)
    if "--crate-name" not in args or "--out-dir" not in args:
        os.execv(stock, [stock, *args])
    name = args[args.index("--crate-name")+1]
    with (folder / (name+".dispatch")).open("x") as f:
        json.dump(dict(command=[stock, *args], begin_ns=begin, cwd=os.getcwd()), f)
    if name != "rustc_lexer":
        os.execv(stock, [stock, *args])
    row = dict(begin_ns=begin)
    try:
        sys.stderr.buffer.write(deliver(folder, cfg, args, row))
    except CompilerError as error:
        sys.stderr.buffer.write(error.diagnostics)
        sys.exit(1)
    finally:
        (folder / "receipt.json").write_text(json.dumps(row, indent=2)+"\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
