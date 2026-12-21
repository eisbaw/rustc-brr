"""One resident codegen request for the complete frozen lexer dependency."""
from array import array
import json
from pathlib import Path
import random
import re
import struct
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "whole-instances"))
from check_instances import check, control, compile_lib, harden, member, mono, require, sha, symbols
from probe import patch, require_trap

NAME = "rustc_lexer"


def cases():
    seed = 0xDECAFBAD
    rng = random.Random(seed)
    values = [
        "", "αβ a\u0301", "#!/usr/bin/env rust\nfoo", "#![attr]",
        "0x_ 0b2 1..=4 3.14e-2f64", "/* /* */", "/* /* */ */",
        r'''r##"\n "## br#"raw"# b'x' 'λ' '\n' 'label: r#foo''',
        "\\", "\\x", "\\xg", "\\n", "\\r", "\\0", "\\t", "\\u", "\\u{_}",
        "\\u{d800}", "\\u{41}", "\\u{110000}", "\\u{0000000}", "\\u{1f60a}",
        "\\\n  test", "\r", "\x00", "\\u\\{}", "a" * 2048, "💡" * 64, "#!"+"λ"*80+"\n",
    ]
    values.extend(map(chr, range(128)))
    values.extend(f"\\x{i:02x}" for i in range(256))
    values.extend(f"\\u{{{i:x}}}" for i in range(4096))
    values.extend(chr(i) for i in range(128, 0x110000, 199) if not 0xd800 <= i < 0xe000)
    alphabet = "ar'b#\\\"012+E_../*\n\rλé𝛑💡́中─\x00\xad" + "".join(map(chr, range(128)))
    values += ["".join(rng.choices(alphabet, k=rng.randrange(1, 25))) for _ in range(8000)]
    values += [p.read_text() for p in sorted(check.unicode_source(NAME, "0.1.0").parent.glob("*.rs"))]
    data = b"".join(struct.pack("<I", len(s)) + s for s in map(str.encode, values))
    return dict(seed=seed, count=len(values), sha=sha(data)), data


def compile_lexer(root, mode, xid, source, *, mask=None):
    folder = root / mode
    folder.mkdir()
    rustc = control.RUSTC if mode.startswith("pristine") else check.RUSTC
    cmd = [rustc, "--edition=2018", "--crate-name", NAME, "--crate-type=lib",
           "--emit=dep-info,metadata,link", "-O", "-Cembed-bitcode=no", "-Ccodegen-units=16",
           "-Cstrip=debuginfo", "--out-dir", folder, "--cap-lints", "allow", "--extern",
           f"unicode_xid={xid.with_suffix('.rmeta')}", source]
    backend = {"llvm": "llvm", "oracle": "llvm", "gpu": check.WORKER}.get(mode)
    if mode == "record":
        backend = check.capture(folder)
        cmd.append("-Ztime-passes")
    if mode in ("pristine-mono", "oracle", "record"):
        cmd.append("-Zprint-mono-items=yes")
    if mode == "oracle":
        cmd.extend(["-Cno-prepopulate-passes", "-Zinline-llvm=no"])
    env = check.env_for(folder, NAME, backend)
    if mask is not None:
        env['GPU_SSA_MASK'] = str(mask)
    if backend:
        env.update(RUSTC_GPU_INSTANCES="1", RUSTC_GPU_WIDE=NAME)
    (folder / "command.json").write_text(json.dumps(list(map(str, cmd))))
    ns = check.run(folder, cmd, env=env)
    return folder / f"lib{NAME}.rlib", ns


def execute(archive, xid, data, expected):
    folder = archive.parent
    rustc = control.RUSTC if folder.name == "pristine" else check.RUSTC
    binary = folder / "client"
    subprocess.run([rustc, "-O", "--edition=2021", "--extern", f"subject={archive}",
                    "-L", xid.parent, "-o", binary, HERE / "client.rs"],
                   env=check.env_for(folder), check=True, timeout=120)
    start = time.monotonic_ns()
    rows = subprocess.check_output([binary], input=data, timeout=30)
    elapsed = time.monotonic_ns() - start
    panic = subprocess.check_output([binary, "panic"], timeout=10)
    (folder / "values").write_bytes(rows)
    (folder / "panic").write_bytes(panic)
    require(b"src/lib.rs:163:38" in panic and panic.endswith(b"\ndropped\ncaught\n"), panic)
    require(b"Ident/4 Whitespace/1 Ident/3" in rows and b"LineComment" in rows
            and b"LoneSurrogateUnicodeEscape" in rows and b"Ok('A') Ok(65)" in rows, "corpus")
    if expected is not None:
        require(panic == expected[1], panic)
        if rows != expected[0]:
            diff = next(((a[:150], b[:150]) for a, b in zip(rows.splitlines(),
                         expected[0].splitlines()) if a != b), "length")
            raise RuntimeError(f"mismatch {folder} {diff}")
    return (rows, panic), dict(runtime_ns=elapsed, executable=binary.stat().st_size,
                               archive=archive.stat().st_size, result=sha(rows),
                               panic=panic.decode())


def rejection(root):
    failures = {}
    for case, reason, text in [
        ("guard", "active cleanup", """
            struct Guard<'a>(&'a mut u64);
            #[inline(never)] fn effect()->u64 { 7 }
            impl Drop for Guard<'_> {
                fn drop(&mut self) { *self.0=effect() }
            }
            pub fn first(s:&str, p:&mut u64)->char {
                let _guard=Guard(p); s.chars().next().unwrap()
            }"""),
        ("opaque_drop", "active cleanup", """
            struct Guard;
            impl Drop for Guard {
                fn drop(&mut self) { core::hint::black_box(123u32); }
            }
            pub fn first(s:&str)->char {
                let _guard=Guard; s.chars().next().unwrap()
            }"""),
        ("upcast", "unsize", "pub trait A{} pub trait B:A{} pub fn f(x:&dyn B)->&dyn A{x}"),
        ("float", "floating-point operation", "pub fn f(x:&f32,y:&f32)->bool{*x==*y}"),
        ("cast", "wide integer cast", "pub fn f(y:&mut u128,x:u64){*y=x as u128}"),
        ("not", "wide complement", "pub fn f(x:&u128,y:&mut u128){*y=!*x}"),
        ("switch", "wide switch", "pub fn f(x:&u128)->u8{match *x {0=>1,1=>2,_=>5}}"),
    ]:
        out = root / case
        out.mkdir()
        source = out / "lib.rs"
        source.write_text(text)
        env = check.env_for(out, "bad", check.capture(out))
        env.update(RUSTC_GPU_INSTANCES="1", RUSTC_GPU_WIDE="bad")
        check.run(out, [check.RUSTC, "-O", "--edition=2021", "--crate-name=bad",
                        "-Cembed-bitcode=no", "--crate-type=lib", "--out-dir", out, source], env=env, reject=reason)
        require(not (out / "request").exists() and not list(out.glob("*.rlib")), case)
        failures[case] = reason
    # These valid shapes need more than 192 native instructions in one
    # fragment. Check both the prologue and the body on real compiler inputs.
    arms = ",".join(f"{0x1020394050607080+i}=>{31*i+5}" for i in range(32))
    args = ",".join(f"_a{i}:[u64;16]" for i in range(6))
    for case, text in [
        ("switches", "pub fn f(x:u64)->u64{match x{" + arms + ",_=>0}}"),
        ("indirect", "pub fn f(" + args + "){}"),
    ]:
        out = root / case
        out.mkdir()
        source = out / "lib.rs"
        source.write_text(text)
        env = check.env_for(out, case, check.WORKER)
        env.update(RUSTC_GPU_INSTANCES="1", RUSTC_GPU_WIDE=case)
        check.run(out, [check.RUSTC, "-O", "--edition=2021", f"--crate-name={case}",
                        "-Cembed-bitcode=no", "--crate-type=lib", "--out-dir", out, source],
                  env=env, reject="native fragment capacity")
        require(not list(out.glob("*.rlib")), case)
        failures[case] = "native fragment capacity"
    return failures


def overlap(root):
    """The pair read in *dst = *src must finish before the first destination store."""
    folder = root / "overlap"
    folder.mkdir()
    source = folder / "lib.rs"
    # The ordinary frontend inserts a temporary, masking the original
    # pair-copy defect. Force a single MIR assignment in both compilers.
    source.write_text("""#![feature(custom_mir,core_intrinsics)]
#![allow(internal_features)]
use core::intrinsics::mir::*;
#[custom_mir(dialect = "runtime", phase = "optimized")]
pub unsafe fn shift(dst:*mut (u64,u64), src:*const (u64,u64)) {
    mir! { { *dst = *src; RET = (); Return() } }
}
""")
    client = folder / "main.rs"
    client.write_text("""fn main() {
        let mut data = [1u64, 2, 3];
        let p = data.as_mut_ptr();
        unsafe { subject::shift(p.add(1).cast(), p.cast()); }
        assert_eq!(data, [1, 1, 2]);
        unsafe { subject::shift(p.cast(), p.add(1).cast()); }
        assert_eq!(data, [1, 2, 2]);
    }""")
    for mode in ("pristine", "gpu"):
        out = folder / mode
        out.mkdir()
        rustc = control.RUSTC if mode == "pristine" else check.RUSTC
        env = check.env_for(out)
        if mode == "gpu":
            env.update(RUSTC_GPU_WHOLE="pairs", RUSTC_GPU_BACKEND=str(check.capture(out)),
                       RUSTC_GPU_INSTANCES="1", RUSTC_GPU_WIDE="pairs")
        check.run(out, [rustc, "-O", "--edition=2021", "--crate-name=pairs",
                        "-Cembed-bitcode=no", "--crate-type=lib", "--out-dir", out, source], env=env)
        archive = out / "libpairs.rlib"
        binary = out / "client"
        subprocess.run([rustc, "-O", "--edition=2021", "--extern", f"subject={archive}",
                        client, "-o", binary], env=check.env_for(out), timeout=90, check=True)
        subprocess.run([binary], check=True, timeout=30)
    words = array("I", (out / "request").read_bytes())
    require(any(words[p] == 1 and words[p+5] == words[p+15] == 9 and words[p+19] == 16
                for d in range(6, 6 + 12 * words[2], 12) if words[d] == 1
                for p in range(words[d+4], words[d+4] + 20*words[d+5], 20)),
            "no directly overlapping pair copy in captured MIR")
    return sha(member(archive))


def imports(path):
    out = subprocess.check_output(["nm", "-u", path], text=True, stderr=subprocess.PIPE)
    return sorted({v[-1] for l in out.splitlines() if len(v := l.split()) == 2 and v[0] == "U"})


def data_relocations(w, objects, obj):
    """Check all offsets, symbol remaps and addends independently of readelf."""
    def section(index):
        return struct.unpack_from("<QQ", obj, 64 * (index + 1) + 24)
    sym, _ = section(4)
    rel, size = section(7)
    actual = [struct.unpack_from("<QQQ", obj, pos) for pos in range(rel, rel + size, 24)]
    expected = []
    for i in objects:
        symbol = 1 + (i - 6) // 12
        base, = struct.unpack_from("<Q", obj, sym + 24*symbol + 8)
        for j in range(w[i+7]):
            p = w[i+8] + 4*j
            target = 1 + w[6 + 512 * 12 + w[p+1]]
            expected.append((base + w[p], (target << 32) | 257, w[p+2] | w[p+3] << 32))
    require(actual == expected, "wrong data relocation")
    return rel


def verify_object(folder, archive, oracle, rows, data):
    request = (folder / "request").read_bytes()
    reply = (folder / "reply").read_bytes()
    obj = member(archive)
    require(obj == reply[:-16] == member(folder / f"lib{NAME}.rlib"), "wrong archive member")
    path = folder / "result.o"
    path.write_bytes(obj)
    names = symbols(path)
    require(symbols(oracle) == names, f"wrong definitions {names ^ symbols(oracle)}")
    a = folder / f"lib{NAME}.rlib"
    require(mono(a) == mono(oracle) and len(names) == len(mono(a)), "different inventory")
    w = array("I", request)
    require(w[0] == 0x37555047 and w[1]*4 == len(request), "GPU7 header")
    desc = list(range(6, 6+12*w[2], 12))
    objects = [i for i in desc if w[i] == 2]
    external = [request[4*w[i+1]:4*w[i+1]+w[i+2]-1].decode() for i in desc if w[i] == 3]
    require(sorted(external) == imports(path), "wrong runtime imports")
    rels = control.output("readelf", "-rW", path)
    frames = control.output("readelf", "-wf", path)
    (folder / "relocations").write_text(rels)
    (folder / "frames").write_text(frames)
    (folder / "disassembly").write_text(control.output("objdump", "-dr", path))
    require(frames.count(" FDE ") == len(names) == rels.count("R_AARCH64_PREL32"), "unwind")
    pointers = sum(w[i+7] for i in objects)
    require(pointers > 0 and rels.count("R_AARCH64_ABS64") == pointers, "data relocations")
    require("R_AARCH64_CALL26" in rels and "is_xid_start" in rels
            and "is_xid_continue" in rels, "XID linkage")
    rel_start = data_relocations(w, objects, obj)
    mutant = bytearray(obj)
    mutant[rel_start + 16] ^= 1
    try:
        data_relocations(w, objects, mutant)
    except RuntimeError as err:
        require(str(err) == "wrong data relocation", err)
    else:
        raise RuntimeError("changed addend escaped validation")
    # Change one actual data relocation to point outside the symbol table.
    def reject(where, value, reason, *, extra=()):
        bad = w[:]
        bad[where:where+len(value)] = array("I", value)
        if extra:
            bad[call+10] = len(bad)
            bad.extend(extra)
            bad[1] = len(bad)
        p = subprocess.run([check.WORKER], input=bad.tobytes(), capture_output=True, timeout=30)
        require(p.returncode == 1 and not p.stdout and reason in p.stderr, p.stderr)
        return p.stderr.decode().strip()

    fns = [i for i in desc if w[i] == 1]
    ops = [w[f+4] + 20*j for f in fns for j in range(w[f+5])]
    addr = next(i for i in ops if w[i] == 25)
    agg = next(i for i in ops if w[i] == 24 and w[i+2])
    call = next(i for i in ops if w[i] == 41 and w[i+2])
    d = next(i for i in objects if w[i+7])
    malformed = [
        reject(call+1, [0x807], b"wide register ABI"),
        # Eight GPRs plus two integer stack slots, or eight SIMD registers.
        reject(call+2, [11], b"wide register count", extra=[8, 1, 0, 0, 0, 8]*11),
        reject(call+2, [9], b"wide register count", extra=[0x20008, 1, 0, 0, 0, 8]*9),
        reject(6 + 512*12, [w[7 + 512*12]], b"duplicate wide symbol"),
        reject(w[d+8]+1, [w[2]], b"wide symbol"),
        reject(addr+5, [1, 0xffffffff, 0, 0, 8], b"wide place required"),
        reject(w[agg+3], [0x6000], b"wide aggregate bounds"),
        reject(w[call+10], [65535, 1, 0xffffffff, 0, 0, 8], b"wide indirect argument"),
        reject(fns[0]+9, [w[fns[0]+4]], b"wide mutable alias"),
    ]
    binary = archive.parent / "client"
    reached = []
    for name in ("first_token", "scan_escape", "unescape_char", "is_id_start"):
        (symbol,) = [s for s in names if name in s and "or_byte" not in s]
        reached.append(require_trap(binary, folder / name, symbol, input=data))
        if name == "first_token":
            reached.append(require_trap(binary, folder / "panic-trap", symbol, ["panic"]))
        if name == "is_id_start":
            wrong = folder / "wrong"
            patch(binary, wrong, symbol, trap=False)
            altered = subprocess.check_output([wrong], input=data, timeout=30)
            mismatches = sum(x != y for x, y in zip(rows.splitlines(), altered.splitlines()))
            require(mismatches, "wrong executable accepted")
    log = (folder / "stderr").read_text()
    require("LLVM_passes" not in log and "GPU wide" in log, log)
    (line,) = [row for row in log.splitlines() if row.startswith("GPU whole ")]
    metrics = dict(t.split("=") for t in line.split()[2:])
    metrics["host"] = [s for s in log.splitlines() if re.search(
        r"GPU wide|type_check_crate|MIR_checking|monomorphization|partition_and|generate_crate_metadata|link_rlib", s)]
    metrics.update(mono=mono(a), definitions=sorted(names), imports=external, allocations=len(objects),
                   pointers=pointers, traps=reached, mutations=mismatches, malformed=malformed,
                   request=sha(request), object=sha(obj))
    metrics["profile"] = check.profile(folder, metrics, wide=True)
    metrics["sanitizer"] = harden.replay(folder, request, reply)
    return metrics


def main():
    root = check.begin("whole-lexer-")
    source = check.unicode_source(NAME, "0.1.0")
    xid_src = check.unicode_source("unicode-xid", "0.2.6")
    meta, data = cases()
    (root / "cases").write_bytes(data)
    xid = root / "xid"
    xid.mkdir()
    modes = {}
    expected = None
    for mode in ("pristine", "disabled", "llvm", "gpu"):
        dep, xid_ns = compile_lib(xid, "unicode_xid", xid_src, mode)
        archive, ns = compile_lexer(root, mode, dep, source)
        expected, modes[mode] = execute(archive, dep, data, expected)
        modes[mode].update(xid_ns=xid_ns, rustc_ns=ns)
    stock, _ = compile_lexer(root, "pristine-mono", xid / "pristine/libunicode_xid.rlib", source)
    oracle, _ = compile_lexer(root, "oracle", dep, source)
    capture, _ = compile_lexer(root, "record", dep, source)
    metrics = verify_object(capture.parent, archive, oracle, expected[0], data)
    metrics.update(stock=mono(stock), modes=modes, corpus=meta, reject=rejection(root),
                   overlap=overlap(root))
    (root / "results.json").write_text(json.dumps(metrics, indent=2) + "\n")
    print(root / "results.json")


if __name__ == "__main__":
    main()
