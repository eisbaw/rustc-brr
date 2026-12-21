"""TASK-051 single-submission source library and independent stock consumers."""
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "slice.tmpl"
CLIENT = HERE.parent / "whole-instances/client.rs"
sys.path.insert(0, str(HERE.parent/"source-rlib"))
import check_library as library
from check_library import check, control, model, harden, probe, sha, require, WORKER
import check_instances as reference


def sources(src, template):
    return [src] + sorted(p for p in src.parent.glob("*.rs") if p != src) + [template]


def raw(src, template, scope):
    files = sources(src, template)
    buf = bytearray(struct.pack("<II", len(files), 1))
    for f in files:
        name, data = f.stem.encode(), f.read_bytes()
        buf += struct.pack("<II", len(name), len(data)) + name + data
    words = (56 + len(buf) + 3)//4
    return (struct.pack("<4s5I", b"SRC4", words, len(buf), 32, 0, 0) +
            scope + buf.ljust(words*4-56, b"\0"))


def build(root, label, src, template=TEMPLATE, *, native=False, metadata=False,
          record=True, stale=None, trace=False, rejection=None, mask=None):
    out = root/label
    out.mkdir()
    target = out/"libunicode_xid.rlib"
    meta = target.with_suffix(".rmeta")
    mode = "dep-info,metadata" if metadata else "dep-info,metadata,link"
    cmd = [check.RUSTC, "--edition=2015", "--crate-name", "unicode_xid", "--crate-type=lib",
           "--emit=" + mode, "-O", "-Cembed-bitcode=no", "-Ccodegen-units=16", "-Cstrip=debuginfo",
           "--out-dir", out, src, "--cfg", 'feature="default"', "--cap-lints", "allow"]
    worker = check.capture(out, stale) if record else WORKER
    env = check.env_for(out)
    env.update(RUSTC_GPU_SOURCE_RLIB="unicode_xid", RUSTC_GPU_REQUIRE_SOURCE_RLIB="1",
               RUSTC_GPU_SOURCE_BUNDLE=str(template), RUSTC_GPU_BACKEND=str(worker))
    if mask is not None:
        env['GPU_SSA_MASK'] = str(mask)
    if not native:
        env["RUSTC_GPU_SOURCE_ABI"] = control.PIN[:9]
        cmd.extend(["--sysroot", control.SYSROOT])
    if trace:
        cmd = ["strace", "-f", "-s", "512", "-e", "trace=execve", "-o", out/"exec",
               *cmd, f"-Zself-profile={out}"]
    (out/"cmd.json").write_text(json.dumps(list(map(str, cmd))))
    elapsed = check.run(out, cmd, env=env, reject=rejection)
    log = (out/"stderr").read_text()
    dep = out/"unicode_xid.d"
    if rejection:
        require(not any(p.exists() for p in [target, meta, dep]) and (out/"request").is_file(), log)
        return
    require(meta.is_file() and target.exists() != metadata, out)
    require(f"source_bodies=0 source_mir_keys=0 linked={int(not metadata)}" in log and
            log.count("GPU receipt crate=unicode_xid ") == 1, log)
    deps = dep.read_text()
    for path in [src, worker, template]:
        require(f"{path}:" in deps, deps)
    require(all(f"{p}:" in deps for p in sources(src, template)), deps)
    if record:
        request, reply = (out/"request").read_bytes(), (out/"reply").read_bytes()
        require(request == raw(src, template, request[24:56]), "host-supplied selection or body")
        require(reply[-16:] == model.digest(request) + model.digest(reply[:-16]), "wrong receipt")
        if not metadata:
            require(reference.member(target) == reply[:-16], "CPU body substitution")
    return (meta if metadata else target), elapsed


def tables(src):
    # Independent expansion of the two literal arrays, no binary search.
    text = (src.parent/"tables.rs").read_text()
    chars = bytearray(0x110000)
    arrays = {}
    for bit, name in enumerate(("XID_Start_table", "XID_Continue_table")):
        body = text.split("static " + name, 1)[1].split("];", 1)[0]
        values = [int(x, 16) for x in re.findall(r"\\u\{([0-9a-f]+)\}", body)]
        require(len(values) == 2*(684, 800)[bit], name)
        arrays[name] = struct.pack(f"<{len(values)}I", *values)
        for lo, hi in zip(values[::2], values[1::2]):
            for i in range(lo, hi+1):
                chars[i] |= (1 << bit)
    return bytes(chars[:0xd800] + chars[0xe000:]), arrays


def inspect(archive, arrays):
    obj = reference.member(archive)
    out = archive.parent
    path = out/"result.o"
    path.write_bytes(obj)
    def section(i):
        start, size = struct.unpack_from("<QQ", obj, 64*(i+1)+24)
        return obj[start:start+size]
    data, strings = section(2), section(5)
    symbols = [None]
    for i, _, _, sec, addr, size in list(struct.iter_unpack("<IBBHQQ", section(4)))[1:]:
        symbols.append((strings[i:].split(b"\0")[0].decode(), sec, addr, size))
    record = strings.index(b"API4")
    mask, methods = struct.unpack_from("<II", strings, record+4)
    require(mask == 0b1011 and methods == 2, "wrong cfg, active module or template")
    ptrs = list(struct.iter_unpack("<QQq", section(7)))
    require(len(ptrs) == 2, ptrs)
    for name, array in arrays.items():
        [(idx, (_, _, start, size))] = [(i, s) for i, s in enumerate(symbols)
            if s and s[0].endswith(name) and s[3] == len(array)]
        [(_, _, ptr, _)] = [s for s in symbols if s and s[0].endswith(name) and s[3] == 16]
        require(data[start:start+size] == array and (ptr, (idx<<32)|257, 0) in ptrs and
                struct.unpack_from("<Q", data, ptr+8)[0] == len(array)//8, name)
    funcs = [s[0] for s in symbols[1:] if s[1] == 1]
    require(len(funcs) == 7 and len(symbols) == 12, symbols)
    relocs = control.output("readelf", "-rW", path)
    (out/"readelf").write_text(relocs)
    require(relocs.count("R_AARCH64_CALL26") == 7 and relocs.count("R_AARCH64_ADR_PREL") == 2,
            relocs)
    return dict(symbols=symbols, functions=funcs, pointer_relocations=ptrs, active=mask,
                elf_bytes=len(obj), sha=sha(obj))


def verify_trait(archive):
    out = archive.parent
    cmd = [control.RUSTC, "--edition=2021", "-O", "--extern", f"subject={archive}"]
    subprocess.run([*cmd, HERE/"generic.rs", "-o", out/"generic"], check=True)
    subprocess.run([out/"generic"], check=True)
    bad = (HERE/"generic.rs").read_text().replace("classify('α')", "classify(0u32)")
    result = subprocess.run([*cmd, "-", "--emit=metadata", "--out-dir", out],
                            input=bad.encode(), capture_output=True)
    require(result.returncode == 1 and b"E0277" in result.stderr and b"UnicodeXID" in result.stderr,
            result.stderr)


def edits(root, src, capture, expected):
    work = root/"copy"
    shutil.copytree(src.parent, work)
    template = root/TEMPLATE.name
    shutil.copyfile(TEMPLATE, template)
    baseline, _ = build(root, "unchanged", work/"lib.rs", template)
    unchanged = (baseline.parent/"request").read_bytes()
    require(unchanged == (capture/"request").read_bytes() and
            (baseline.parent/"reply").read_bytes() == (capture/"reply").read_bytes(),
            "disposable baseline differs from registry")
    log = dict(baseline=sha(unchanged))
    path = work/"lib.rs"
    sibling = work/"zz_inactive.rs"
    sibling.write_text("invalid inactive Rust\n")
    extra, _ = build(root, "inactive", path)
    obj = reference.member(extra)
    require(struct.unpack_from("<I", obj, obj.index(b"API4")+4)[0] == 0b10011,
            "inactive sibling changed active module set")
    sibling.unlink()
    restored, _ = build(root, "without-inactive", path)
    require((restored.parent/"request").read_bytes() == unchanged,
            "removing sibling left stale inputs")
    path.write_text("#![cfg_attr(all(), cfg(any()))]\n" + src.read_text())
    build(root, "active-cfg", path, rejection="device rejected")
    path.write_text(src.read_text())
    # Keep both digests consistent so only structural validation can catch it.
    obj = bytearray((capture/"reply").read_bytes()[:-16])
    start, size = struct.unpack_from("<QQ", obj, 64*5+24)
    symbol = next(i for i in range(start+24, start+size, 24)
                  if obj[i+4] & 15 == 1 and obj[i+5] == 2 and obj[i+6] == 2)
    struct.pack_into("<Q", obj, symbol+8, 2**64-1)
    forged = root/"bad-data.reply"
    forged.write_bytes(obj + model.digest(unchanged) + model.digest(obj))
    build(root, "bad-data", path, stale=forged, rejection="wrong whole crate response")
    for label, path, old, new in [
            ("tables", work/"tables.rs", r"\u{aa}", r"\u{ab}"),
            ("template", template, "div half size 2", "div half size 02")]:
        if label == "template":
            shutil.copyfile(src.parent/"tables.rs", work/"tables.rs")
        base = path.read_text()
        require(old in base, old)
        path.write_text(base.replace(old, new))
        build(root, label+"-stale", work/"lib.rs", template, stale=baseline.parent/"reply",
              rejection="wrong whole crate response")
        changed, _ = build(root, label, work/"lib.rs", template)
        first = changed.parent
        clean, _ = build(root, label+"-clean", work/"lib.rs", template)
        gold, _ = reference.compile_lib(first, "unicode_xid", work/"lib.rs", "pristine")
        independent = tables(work/"lib.rs")[0]
        require((independent != expected) == (label == "tables"), label)
        for library_path in (changed, clean, gold):
            library.consumer(library_path, CLIENT, independent)
        request = (first/"request").read_bytes()
        require(request[24:56] != unchanged[24:56] and
                request == (clean.parent/"request").read_bytes() and
                reference.member(changed) == reference.member(clean), label)
        log[label] = dict(input=sha(request), result=sha(independent), stale="rejected")
    # Force a semantic change in the supplied generic template. Returning
    # false in the hit block is safe and must remove all non-ASCII matches.
    template.write_text(TEMPLATE.read_text().replace("return true", "return false"))
    changed, _ = build(root, "bad-template", work/"lib.rs", template)
    wrong = expected[:128] + bytes(len(expected)-128)
    library.consumer(changed, CLIENT, wrong)
    log["wrong_search_bytes"] = sum(x != y for x, y in zip(expected, wrong))
    require(log["wrong_search_bytes"], "template not instantiated")
    # Change an ASCII predicate in source, independently of the arrays.
    path = work/"lib.rs"
    path.write_text(path.read_text().replace("'a' <= self", "'b' <= self", 1))
    changed, _ = build(root, "predicate", path)
    golden = bytearray(expected)
    golden[ord("a")] &= ~1
    library.consumer(changed, CLIENT, golden)
    require(golden != expected, "predicate mutation")
    path.write_text(src.read_text())
    path = work/"tables.rs"
    path.write_text(path.read_text().replace("XID_Start_table)", "XID_Continue_table)"))
    changed, _ = build(root, "table-index", work/"lib.rs")
    wrong = bytes(v if i < 128 else v | (v >> 1) for i, v in enumerate(expected))
    library.consumer(changed, CLIENT, wrong)
    require(wrong != expected, "index mutation")
    log["wrong_index_bytes"] = sum(x != y for x, y in zip(expected, wrong))
    path.write_text(path.read_text().replace("if lo > c", "if unknown > c"))
    build(root, "invalid", work/"lib.rs", metadata=True, rejection="device rejected")
    return log


def variants(root):
    """Reuse the template with another trait, module, closure and element type."""
    work = root/"chars"
    work.mkdir()
    src = work/"lib.rs"
    src.write_text("""#![no_std]
use chars::ops;
pub use chars::VALUE;
mod chars;
pub trait Lookup { fn present(self)->bool; }
impl Lookup for char { fn present(self)->bool { ops::contains(self) } }
""")
    table = work/"chars.rs"
    test = root/"scalar.rs"
    test.write_text("""use subject::Lookup;
fn main(){ for c in 'a'..='z' { print!("{}", c.present() as u8); } }
""")
    body = """pub const VALUE:(u64,u64,u64)=(1,2,3);
fn lookup(c:char,r:&[char])->bool{
use core::cmp::Ordering::{Equal,Greater,Less};
r.binary_search_by(|&x|{if x<c { Less } else if x>c { Greater } else { Equal }}).is_ok()
}
pub mod ops {
static DATA:&[char]=&[VALUES];
pub fn contains(c:char)->bool{super::lookup(c,DATA)}
}
"""
    observed = {}
    for kind, values in [("empty", ""), ("one", "z"), ("duplicates", "acddmz")]:
        table.write_text(body.replace("VALUES", ",".join(map(repr, values))))
        archive, _ = build(root, kind, src)
        expected = bytes(48+int(chr(c) in values) for c in range(97, 123))
        library.consumer(archive, test, expected)
        observed[kind] = expected.decode()
    original, module = src.read_text(), table.read_text()
    for label, path, text in [
        ("bad-root", src, "#![no_std] use"),
        ("duplicate-method", src, original.replace("fn present(self)->bool;",
                                                    "fn present(self)->bool;"*2)),
        ("duplicate-table", table, module.replace("pub mod ops {",
                                                   "pub mod ops { static DATA:&[char]=&[];")),
    ]:
        path.write_text(text)
        build(root, label, src, rejection="device rejected")
        path.write_text(original if path == src else module)
    # Concurrent invalid bodies in the public method and module. The first
    # error must agree across the serial and device schedules on every replay.
    src.write_text(original.replace("ops::contains(self)", "ops::missing(self)"))
    table.write_text(module.replace("super::lookup", "super::missing"))
    build(root, "two-errors", src, rejection="device rejected")
    invalid = root/"two-errors"
    raw = (invalid/"request").read_bytes()
    expected = (invalid/"reply").read_bytes()
    for worker in [WORKER.with_name("source-flat"), WORKER, WORKER]:
        actual = subprocess.check_output([worker], input=raw, env=check.env_for(root), timeout=60)
        require(actual == expected and expected[:4] == b"HIR!", "unstable bundle diagnostic")
    src.write_text(original)
    table.write_text(module)
    malformed = root/"bad.tmpl"
    malformed.write_text("binary_search_by T F is_ok\n" + "apply cmp F 0\n"*11 + "goto missing\n")
    build(root, "bad-label", src, malformed, rejection="device rejected")
    malformed.write_text("binary_search_by T F is_ok\ngoto use\nlabel skipped\ninit x 1\n"
                         "goto use\nlabel use\nbranch x eq 1 hit miss\n"
                         "label hit\nreturn true\nlabel miss\nreturn false\n")
    build(root, "uninitialized", src, malformed, rejection="device rejected")
    malformed.write_text("binary_search_by T F is_ok\n" + "init x 1\n"*95 + "return true\n")
    build(root, "operation-limit", src, malformed, rejection="device rejected")
    # Four of every declaration family require 28 slots. Capacity is 24.
    def repeat(text):
        for i in range(4):
            part = text
            for name in ("present", "contains", "DATA", "lookup"):
                part = part.replace(name, name+str(i))
            yield part
    decl = "fn present(self)->bool;"
    impl = "fn present(self)->bool { ops::contains(self) }"
    src.write_text(src.read_text().replace(decl, "".join(repeat(decl)))
                   .replace(impl, "".join(repeat(impl))))
    head, rest = body.split("fn lookup")
    search, ops = rest.split("pub mod ops {")
    table.write_text(head + "".join(repeat("fn lookup"+search)) + "pub mod ops {" +
                     "".join(repeat(ops.rsplit("}", 1)[0].replace("VALUES", "'a'"))) + "}")
    subprocess.run([control.RUSTC, src, "--crate-type=lib", "--out-dir", root], check=True)
    build(root, "capacity", src, rejection="device rejected")
    for case in ("capacity", "bad-label", "uninitialized", "operation-limit", "bad-root"):
        out = root/case
        tool = "initcheck" if case == "bad-root" else "memcheck"
        log = out/(tool + ".log")
        result = subprocess.run(["compute-sanitizer", "--tool", tool,
                                 "--error-exitcode", "42", "--log-file", log, WORKER],
                                input=(out/"request").read_bytes(), capture_output=True, timeout=90)
        require(not result.returncode and b"ERROR SUMMARY: 0 errors" in log.read_bytes()
                and result.stdout == (out/"reply").read_bytes(), result.stderr)
    return observed


def main():
    root = check.begin("source-unicode-")
    src = check.unicode_source("unicode-xid", "0.2.6")
    expected, arrays = tables(src)
    counts = [sum(bool(x & mask) for x in expected) for mask in (1, 2)]
    require(len(expected) == 1112064 and counts == [141246, 144522], counts)
    report = dict(scalars=len(expected), counts=counts, expected=sha(expected),
                  inputs={p.name: sha(p.read_bytes()) for p in sources(src, TEMPLATE)})
    for mode in ("pristine", "llvm", "oracle"):
        lib, ns = reference.compile_lib(root, "unicode_xid", src, mode)
        if mode == "oracle":
            mono = reference.mono(lib)
            require(len(mono) == 14 and len([m for m in mono if "binary_search_by" in m]) == 1
                    and sum("::is_xid_" in m for m in mono) == 2, mono)
            rel = control.output("readelf", "-rW", lib)
            require(rel.count("R_AARCH64_ABS64") >= 2, rel)
            (lib.parent/"readelf").write_text(rel)
            data = lib.read_bytes()
            require(all(buf in data for buf in arrays.values()), "CPU tables mismatch")
            report["cpu"] = dict(mono=mono, relocations=sha(rel.encode()), bytes=len(data))
            continue
        compiler = control.RUSTC if mode == "pristine" else check.RUSTC
        report[mode] = dict(wall_ns=ns, **library.consumer(lib, CLIENT, expected, compiler=compiler))
    for label, native in [("gpu", False), ("native", True)]:
        lib, ns = build(root, label, src, native=native, record=False)
        device = inspect(lib, arrays)
        compiler = check.RUSTC if native else control.RUSTC
        meta = control.output(compiler, "-Zls=root", lib)
        require(" core-" in meta and " std-" not in meta, meta)
        report[label] = dict(wall_ns=ns, device=device, log=(lib.parent/"stderr").read_text(),
                             **library.consumer(lib, CLIENT, expected, compiler=compiler))
        if not native:
            verify_trait(lib)
            report["traps"] = [probe.require_trap(lib.parent/"client", root/f"trap-{i}", name)
                               for i, name in enumerate(device["functions"])]
    capture, _ = build(root, "capture", src, trace=True)
    out = capture.parent
    data, reply = (out/"request").read_bytes(), (out/"reply").read_bytes()
    require(reference.member(capture) == reference.member(root/"gpu/libunicode_xid.rlib"),
            "trace object changed")
    meta, _ = build(root, "meta", src, metadata=True, trace=True)
    require((meta.parent/"request").read_bytes() == data and
            (meta.parent/"reply").read_bytes() == reply, "metadata disagrees")
    library.consumer(meta, CLIENT, expected)
    report["traces"] = [library.process_trace(path) for path in (out, meta.parent)]
    line, = [l for l in (out/"metrics").read_text().splitlines() if l.startswith("GPU whole ")]
    info = dict(pair.split("=") for pair in line.split()[2:])
    require(int(info["upload"]) == len(data), line)
    report.update(input=sha(data), request_bytes=len(data), metrics=info,
                  profile=check.profile(out, info, early=True, memory=True, bundle=True),
                  sanitizer=harden.replay(out, data, reply))
    report["variants"] = variants(root)
    report["edits"] = edits(root, src, out, expected)
    (root/"result.json").write_text(json.dumps(report, indent=2))
    print(len(expected), "scalars", len(report["traps"]), "individually trapped definitions")


if __name__ == "__main__":
    main()
