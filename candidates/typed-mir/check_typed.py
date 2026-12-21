"""Diagnostic GPU4 release correctness, quality and trace gate on GX10."""
import collections
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / n) for n in ("whole-backend", "whole-regalloc", "whole-memory")]
import check
from check import UNICODE, RUSTC, WORKER, control, require, sha
import check_memory as memory
import harden
import measure as quality

MODES = ["control", "llvm", "unoptimized", "gpu"]
FLAGS = ["--edition=2021", "-O", "-Ccodegen-units=1", "-Zcross-crate-inline-threshold=never",
         "-Zinline-mir=yes", "-Zinline-mir-hint-threshold=1000", "-Zinline-mir-threshold=120"]
TRANSFORMS = ("folded", "copies", "branches", "proved", "reductions", "fallthrough")


def build(root, name, source, mode, reject=None, *, mask=None):
    folder = root / mode
    folder.mkdir()
    rustc = control.RUSTC if mode == "control" else RUSTC
    backend = {"control": None, "llvm": "llvm"}.get(mode, WORKER)
    capture = mode == "record" or reject
    if capture:
        backend = check.capture(folder)
    env = check.env_for(folder, name, backend, early=True)
    if backend:
        env["RUSTC_GPU_TYPED"] = "1"
    if mask is not None:
        env['GPU_SSA_MASK'] = str(mask)
    if mode == "unoptimized":
        env["GPU_TYPED_NO_OPT"] = "1"
    cmd = [rustc, *FLAGS, "--crate-name", name, "-Cembed-bitcode=no", "--crate-type=rlib", "--out-dir", folder, source]
    if capture:
        cmd.append("-Zprint-mono-items=yes")
    elapsed = check.run(folder, cmd, env=env, reject=reject)
    rlib = folder / f"lib{name}.rlib"
    if reject:
        require(not rlib.exists() and not (folder / "request").exists(), "partial fallback")
    return rlib, elapsed


def link(rlib, client):
    folder = rlib.parent
    rustc = control.RUSTC if folder.name == "control" else RUSTC
    binary = folder / client.stem
    subprocess.run([rustc, "--edition=2021", "-O", "--extern", f"subject={rlib}", client,
                    "-o", binary], check=True, timeout=120, env=check.env_for(folder))
    return binary


def metrics(line):
    (line,) = [s for s in line.splitlines() if s.startswith("GPU whole ")]
    return dict(item.split("=") for item in line.split()[2:])


def run(binary, *, reject=False):
    result = subprocess.run([binary], env=dict(check.env_for(binary.parent), RUST_BACKTRACE="0"),
                            timeout=30, capture_output=True)
    binary.with_suffix(".values").write_bytes(result.stdout)
    binary.with_suffix(".messages").write_bytes(result.stderr)
    if reject:
        require(result.returncode == 101 and b"assertion" in result.stderr, result)
    else:
        require(result.returncode == 0, (binary, result.returncode, result.stderr))
    return result.stdout, result.stderr


def mutation(root, rlib, client, obj, asm):
    """Delete the actual store in replace, preserving all other archive bytes."""
    folder = root / "lost-write"
    folder.mkdir()
    (body,) = [b for b in asm.split("\n\n") if b and "replace" in b.splitlines()[0]]
    (pc,) = re.findall(r"^\s*([0-9a-f]+):\s+[0-9a-f]+\s+sturh\s+w0, \[x15\]", body, re.M)
    text = struct.unpack_from("<Q", obj, 64 + 64 + 24)[0]
    archive = bytearray(rlib.read_bytes())
    require(archive.count(obj) == 1, "object missing")
    struct.pack_into("<I", archive, archive.index(obj) + text + int(pc, 16), 0xd503201f)
    bad = folder / rlib.name
    bad.write_bytes(archive)
    _, err = run(link(bad, client), reject=True)
    require(b"[0, 1, 2, 3, 4]" in err, err)
    return dict(nop_pc=pc, exit=101, archive_sha=sha(archive))


def inspect(record, rlib, binary, name, functions, exports):
    folder = record.parent
    data = (folder / "request").read_bytes()
    reply = (folder / "reply").read_bytes()
    obj = memory.member(rlib)
    require(reply[:-16] == obj == memory.member(record), "archive mismatch")
    path = folder / "result.o"
    path.write_bytes(obj)
    symbols = control.output("readelf", "-hSWsr", path)
    frames = control.output("readelf", "-wf", path)
    native = control.output("objdump", "-dr", path)
    linked = control.output("objdump", "-d", binary)
    for file, text in [("readelf", symbols), ("frames", frames), ("native.asm", native)]:
        (folder / file).write_text(text)
    magic, words, n, ops, cgus, local = struct.unpack_from("<6I", data)
    require(magic == 0x34555047 and words * 4 == len(data) and cgus == 1, "wrong GPU4 header")
    mono = (folder / "stdout").read_text().splitlines()
    require(sum(s.startswith("MONO_ITEM fn ") for s in mono) == functions, mono[:10])
    headers = [struct.unpack_from("<IIQQQQIIQQ", obj, 64 + 64 * i) for i in range(10)]
    text, constants, syms, strings = [headers[i][4] for i in (1, 2, 4, 5)]
    require(headers[4][5] == (n + 1) * 24 and headers[4][7] == local + 1, "symbol count")
    linked_defs = set(re.findall(r"^[0-9a-f]+ <([^>]+)>:", linked, re.M))
    direct = set(re.findall(r"\bbl\s+[0-9a-f]+ <([^>]+)>", linked))
    opcodes = collections.Counter()
    definitions, imports, statics = {}, [], 0
    for i in range(n):
        kind, off, length, vis, body, count, alignment, locals_, _, _, blocks, _ = struct.unpack_from(
            "<12I", data, 24 + i * 48)
        symbol = data[4*off:4*off + length-1].decode()
        idx, info, visibility, section, offset, size = struct.unpack_from(
            "<IBBHQQ", obj, syms + (i + 1) * 24)
        require(obj[strings+idx:strings+idx+length] == symbol.encode() + b"\0" and
                vis == visibility and info >> 4 == int(i >= local), symbol)
        if kind == 2:
            statics += 1
            require(section == 2 and info & 15 == 1 and size == count and
                    (constants+offset) % alignment == 0 and
                    obj[constants+offset:constants+offset+size] == data[4*body:4*body+count], symbol)
        elif kind == 3:
            imports.append(symbol)
            require(section == 0 and "panic" in symbol, symbol)
        else:
            require(kind == 1 and section == 1 and info & 15 == 2 and size and
                    symbol in linked_defs, f"missing definition {symbol}")
            if name != "table" or i < local:
                require(symbol in direct, f"missing direct call {symbol}")
            definitions[symbol] = dict(locals=locals_, blocks=blocks, ops=count, bytes=size)
            for pc in range(count):
                opcodes[struct.unpack_from("<I", data, body*4 + pc*80)[0]] += 1
    require(len(definitions) == functions and n-local-len(imports) == exports and
            sum(opcodes.values()) == ops, (len(definitions), n, local, len(imports)))
    require(symbols.count("R_AARCH64_PREL32") == frames.count(" FDE cie=") == functions and
            frames.count("DW_CFA_remember_state") == frames.count("DW_CFA_restore_state") ==
            opcodes[18] and '"zR"' in frames and "r30" in frames, "incomplete unwind")
    if name == "adler2":
        require("str\txzr, [sp]" in native and "umulh" in native, "stack probes and reduction")
    info = metrics((folder / "metrics").read_text())
    for key, value in dict(items=n, ops=ops, upload=len(data), readback=len(obj)+56,
                           elf=len(obj), regalloc=1).items():
        require(int(info[key]) == value, info)
    require(symbols.count("R_AARCH64_CALL26") ==
            opcodes[21] + opcodes[22] + opcodes[28] - int(info["proved"]), "missing call")
    (folder / "definitions.json").write_text(json.dumps(definitions, indent=2))
    result = dict(info, opcodes=dict(opcodes), functions=functions, imports=len(imports),
                  statics=statics, object_sha=sha(obj), input_sha=sha(data),
                  frame_bytes=headers[8][5], text_bytes=headers[1][5],
                  profile=check.profile(folder, info, early=True, memory=True))
    if name in (UNICODE, "mixed", "adler2"):
        result["sanitizer"] = harden.replay(folder, data, reply)
    if name == "state":
        result["mutation"] = mutation(folder, rlib, memory.HERE / "state_client.rs", obj, native)
    return result


def compare(root, name, source, consumer, functions, exports):
    samples, timers = {}, {}
    expected = None
    if name != "mixed":
        timer = quality.timer(root, name)
    for mode in MODES:
        rlib, elapsed = build(root, name, source, mode)
        binary = link(rlib, consumer)
        output, error = run(binary)
        if name == "state":
            _, error = run(link(rlib, HERE / "unwind_client.rs"))
            require(b"the len is 3 but the index is 4" in error and b"mid > len" in error, error)
        if name == "mixed":
            require(b"divide by zero" in error, error)
        # Panic hooks include a process-specific thread id.
        messages = re.sub(rb"thread 'main' \(\d+\)", b"main", error)
        if expected is None:
            expected = (output, messages)
            if name == UNICODE:
                require(output == quality.unicode_oracle(source), "UCD intervals")
            if name == "table":
                require(output == b"".join(check.arithmetic_oracle()), "table oracle")
            if name == "adler2":
                require(len(output.splitlines()) == 78, "missing Adler cases")
        require((output, messages) == expected, (name, mode, messages, expected[1]))
        samples[mode] = dict(rustc_ns=elapsed, archive_bytes=rlib.stat().st_size,
                             output_sha=sha(output), panic=messages.decode(), native=quality.asm(rlib))
        if mode in ("gpu", "unoptimized"):
            samples[mode]["device"] = metrics((rlib.parent / "stderr").read_text())
        if name != "mixed":
            timers[mode] = link(rlib, timer)
    record, _ = build(root, name, source, "record")
    info = inspect(record, rlib, binary, name, functions, exports)
    request = (record.parent / "request").read_bytes()
    replay = subprocess.run([WORKER], input=request, timeout=30, check=True, capture_output=True,
                            env=dict(check.env_for(root), GPU_TYPED_NO_OPT="1"))
    disabled = memory.member(root / "unoptimized" / rlib.name)
    require(replay.stdout[:-16] == disabled and
            all(int(samples["unoptimized"]["device"][k]) == 0 for k in TRANSFORMS),
            "disabled optimizer did not replay the same image")
    if name != "mixed":
        info["runtime"] = quality.timings(timers, MODES)
    return dict(samples=samples, source_sha=sha(source.read_bytes()), disabled_sha=sha(disabled),
                **info)


def negative(root):
    probe = root / "probe.rs"
    probe.write_text("""use core::sync::atomic::AtomicUsize;
static A: AtomicUsize = AtomicUsize::new(0);
pub fn get() -> &'static AtomicUsize { &A }""")
    build(root, "probe", probe, "atomic", reject="mutable allocation for static")
    probe.write_text("""pub fn get(data: &[u8], i: usize, v: Vec<u8>) -> u8 {
        let n = data[i]; drop(v); n
    }""")
    build(root, "probe", probe, "cleanup", reject="GPU unsupported or failed")


def main():
    root = check.begin("typed-mir-")
    negative(root)
    results = {}
    for name in ("state", "mixed", UNICODE, "adler2", "table"):
        folder = root / name
        folder.mkdir()
        source, consumer, functions, exports = {
            "state": (memory.HERE / "state.rs", memory.HERE / "state_client.rs", 6, 4),
            "mixed": (HERE / "mixed.rs", HERE / "mixed_client.rs", 4, 3),
            UNICODE: (check.unicode_source(), None, 2, 2),
            "adler2": (memory.adler_source(), memory.HERE / "adler_client.rs", 4, 3),
            "table": (None, None, check.EXPORTS + 1, check.EXPORTS),
        }[name]
        result = compare(folder, name, source or check.stress(folder),
                         consumer or check.consumer(folder, name), functions, exports)
        results[name] = result
        print("PASS", name, result["ops"], result.get("runtime", {}).get("gpu_ratios"), flush=True)
        (root / "results.json").write_text(json.dumps(results, indent=2))
    for k in TRANSFORMS:
        require(any(int(info[k]) for info in results.values()), f"no {k}")


if __name__ == "__main__":
    main()
