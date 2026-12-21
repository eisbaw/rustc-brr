"""GX10 SRC3. Compare rustc-owned inventories with native GPU objects and live clients."""
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
INSTANCES = HERE.parent / "whole-instances"
sys.path.insert(0, str(HERE.parent / "source-rlib"))
import check_library as library
from check_library import check, control, model, harden, probe, member, require, sha
import check_instances


def records_values():
    result = bytearray()
    for a in range(65536):
        b = a * 65537 ^ 0x11223344
        for rev in (0, 1):
            result.extend(struct.pack("<BI", (a ^ (b >> 8)) & 255 if rev else 0,
                                      (2 * b + 1234567 * rev) & 0xffffffff))
    return bytes(result)


def oracle(root, src):
    # Disable MIR inlining only for this diagnostic. The timed arms retain
    # their ordinary optimizer and use the same materialized public exports.
    out = root / "oracle"
    out.mkdir()
    cmd = [control.RUSTC, *model.FLAGS, src, "--out-dir", out, "-Zprint-type-sizes",
           "-Zprint-mono-items=yes", "-Zinline-mir=no", "--emit=llvm-ir"]
    check.run(out, cmd, env=check.env_for(out))
    data = (out / "stdout").read_text()
    mono = sorted(re.findall(r"^MONO_ITEM fn (.*?) @@", data, re.M))
    sizes = {name: [int(size), int(align)] for name, size, align in
             re.findall(r"print-type-size type: `(.*?)`: (\d+) bytes, alignment: (\d+)", data)}
    require(mono and "unused" not in repr(mono), mono)
    return dict(mono=mono, sizes=sizes, diagnostics=sha(data.encode()))


def decode(obj, source):
    def section(i):
        start, size = struct.unpack_from("<QQ", obj, 64 * (1+i) + 24)
        return obj[start:start+size]

    def name(at):
        return re.match(rb"\w+", source[at:])[0].decode()

    sym = section(4)
    strings = section(5)
    keys, layouts, defs, exports = [], [], {}, []
    tag_locations = []
    for offset in range(24, len(sym), 24):
        start, _, visibility, index = struct.unpack_from("<IBBH", sym, offset)
        require(index == 1, index)
        end = strings.index(b"\0", start)
        symbol = strings[start:end].decode()
        ident = symbol[42:].split("$")[0]
        at = end + 16
        item, subst, parent, argc = struct.unpack_from("<4I", strings, at)
        keys.append((item, subst, parent, symbol))
        defs[item] = ident
        if not visibility:
            exports.append(symbol)
        require(argc == int(symbol[36]) and ident == name(int(strings[end+1:end+9], 16)), symbol)
        if offset == 24:
            at += 16
            n, = struct.unpack_from("<I", strings, at)
            at += 4
            for _ in range(n):
                pos, public, signed, layout, count, a, b = struct.unpack_from("<7I", strings, at)
                at += 28
                tags = {}
                for _ in range(count):
                    variant, tag, payload = struct.unpack_from("<3I", strings, at)
                    tags[name(variant)] = [tag - (256 if signed and tag >= 128 else 0), payload]
                    base, = struct.unpack_from("<Q", obj, 64*6+24)
                    tag_locations.append(base + at + 4)
                    at += 12
                layouts.append(dict(name=name(pos), public=public, signed=signed, tags=tags,
                                    size_align=[layout & 255, (layout >> 8) & 255],
                                    fields=[a, b], offset=layout >> 28))
    types = {3: "u64", 8: "u8", 9: "u16", **{16+i: t["name"] for i, t in enumerate(layouts)}}
    mono = {}
    for item, subst, parent, symbol in keys:
        fn = defs[item] if parent == 0xffffffff else defs[parent] + "::{closure#0}"
        instance = fn + (f"::<{types[subst]}>" if subst else "")
        require(instance not in mono, instance)
        mono[instance] = symbol
    return dict(exports=exports, layouts=layouts, mono=mono, tag_locations=tag_locations)


def reconcile(candidate, reference, enums):
    require(sorted(candidate["mono"]) == reference["mono"], "wrong reachable instance inventory")
    layouts = {a["name"]: a for a in candidate["layouts"]}
    expected = ({"Tagged": [8, 8, 1], "Signed": [8, 0, 0]} if enums else
                {"Small": [8, 8, 1], "Large": [9, 2, 4]})
    require(set(layouts) == set(expected), layouts)
    for name, a in layouts.items():
        require(a["size_align"] == reference["sizes"][name]
                and a["fields"] + [a["offset"]] == expected[name], a)
    if enums:
        require(layouts["Tagged"]["tags"] == {"Empty": [7, 0], "Data": [1, 8]}
                and layouts["Signed"]["tags"] == {"Neg": [-1, 0], "Zero": [0, 0]},
                "wrong enum discriminant")


def must_diverge(candidate, reference, error):
    try:
        reconcile(candidate, reference, True)
    except RuntimeError as caught:
        require(str(caught) == error, caught)
        return error
    raise RuntimeError(f"unnoticed mutation {error}")


def negatives(root, src, obj, inv, reference, request):
    root.mkdir()
    events = []
    text = src.read_text()
    for label, code, error, source in [
        ("generic-add", 1, "E0369", "fn f<T: Copy>(a:T,b:T)->T { a+b } "
         "pub fn g(a:u32,b:u32)->u32 { f(a,b) }"),
        ("inactive", 1, "E0308", "fn dead()->u32{true} pub fn g(a:u32)->u32{a}"),
        ("inactive-width", 12, "out of range", "fn dead()->u32{4294967296u32} "
         "pub fn g(a:u32)->u32{a}"),
        ("move", 3, "E0382", "#[repr(u8)] pub enum E{A=0,B=1} fn take(a:E,b:E)->E{a} "
         "pub fn bad(e:E)->E{take(e,e)}"),
    ]:
        bad = root / (label + ".rs")
        bad.write_text("#![no_std] " + source)
        library.build(root, label + "-stock", bad, mode="stock", error=error, emit="metadata")
        rejected = library.build(root, label, bad, error="device rejected", types=True, record=True)
        require(f"code={code}\n" in (rejected / "stderr").read_text(), label)
        events.append(label)
    for label, code, modified in [
        ("type", 1, text.replace("pair(a, b, second)", "pair(a, second, second)", 1)),
        ("tag", 11, text.replace("Empty = 7", "Empty = 1")),
        ("shadow", 6, "#![no_std]\n#[repr(u8)] pub enum u32 { A(u8)=1, B=2 } "
         "pub fn test(a:u32,b:bool)->bool { b }"),
        ("bound", 6, "#![no_std]\nfn f<Copy: Copy>(a:Copy)->Copy{a} pub fn g(a:u8)->u8{f(a)}"),
        ("no-root", 9, "#![no_std] fn f()->u32{0u32}"),
        ("too-many", 7, "#![no_std] " + "".join(f"pub fn f{i}(a:u64)->u64{{a}}" for i in range(129))),
    ]:
        bad = root / (label + ".rs")
        bad.write_text(modified)
        rejected = library.build(root, label, bad, error="device rejected", types=True, record=True)
        require(f"code={code}\n" in (rejected / "stderr").read_text(), label)
        events.append(label)
    # A removed edge is still well-typed and has the same outputs.
    # Prove inventory checking catches the missing specialization.
    removed = root / "removed.rs"
    removed.write_text(text.replace("choose(b, a, first)", "if first { b } else { a }"))
    archive, _ = library.build(root, "removed", removed, types=True)
    fewer = decode(member(archive), removed.read_bytes())
    events.append(must_diverge(fewer, reference, "wrong reachable instance inventory"))
    altered = bytearray(obj)
    tag = inv["tag_locations"][0]
    altered[tag] = 9
    events.append(must_diverge(decode(altered, src.read_bytes()), reference, "wrong enum discriminant"))
    # Rebind checksums to exercise decoder validation, not the exchange guard.
    altered[tag] = 1
    bad = root / "conflicting-tags"
    bad.write_bytes(altered + model.digest(request) + model.digest(altered))
    for metadata in (False, True):
        library.build(root, f"reply-{metadata}", src, metadata=metadata, types=True, stale=bad,
                      error="invalid device variant")
    # Mutate both signatures in lockstep. Agreement between them cannot make
    # a mutable pointer legal for the typed value-only protocol.
    simple = root / "simple.rs"
    simple.write_text("#![no_std] fn grid(x:u64)->u64{x} pub fn id(x:u64)->u64{x}")
    path, _ = library.build(root, "simple", simple, types=True, record=True)
    raw, receipt = library.receipt(path.parent, simple, b"SRC3")
    start = struct.unpack_from("<Q", receipt, 64*6+24)[0] + 1
    end = receipt.index(b"\0", start)
    require(receipt[start+37] == receipt[end+11] == ord("3"), "argument tag moved")
    for label, changes in [
        ("mutable", [(start+37, b"6"), (end+11, b"6")]),
        ("parent", [(end+24, bytes(4))]),
        ("subst", [(end+20, struct.pack("<I", 3))]),
        ("key-overflow", [(end+16, struct.pack("<I", 128))]),
        ("mid-name", [(end+1, f"{simple.read_bytes().index(b'grid')+2:08x}".encode())]),
    ]:
        altered = bytearray(receipt[:-16])
        for offset, value in changes:
            altered[offset:offset+len(value)] = value
        bad = root / (label + ".reply")
        bad.write_bytes(altered + model.digest(raw) + model.digest(altered))
        library.build(root, label, simple, types=True, stale=bad, error="invalid device interface")
        events.append(label)
    return events


def compare(root, src, client, expected, enums):
    root.mkdir()
    reference = oracle(root, src)
    metrics = {}
    for mode in ("stock", "disabled", "gpu", "native"):
        archive, ns = library.build(root, mode, src, mode=mode, types=True)
        compiler = control.RUSTC if mode in ("stock", "gpu") else check.RUSTC
        meta = control.output(compiler, "-Zls=root", archive)
        require(" core-" in meta and " std-" not in meta, meta)
        exports = None
        if mode in ("gpu", "native"):
            inv = decode(member(archive), src.read_bytes())
            reconcile(inv, reference, enums)
            exports = inv["exports"]
        if enums:
            binary = archive.parent/"layout"
            subprocess.run([compiler, "--edition=2021", HERE/"layout.rs", "--extern",
                            f"subject={archive}", "-o", binary], check=True, timeout=30)
            subprocess.run([binary], check=True, timeout=30)
        metrics[mode] = dict(rustc_ns=ns, dependencies=sha(meta.encode()),
                             **library.consumer(archive, client, expected, compiler=compiler, symbols=exports))
    capture, _ = library.build(root, "capture", src, record=True, trace=True, types=True)
    out = capture.parent
    data, reply = library.receipt(out, src, b"SRC3")
    obj = member(capture)
    require(obj == reply[:-16] == member(root/"gpu/libwarehouse.rlib"), "wrong archived object")
    inv = decode(obj, src.read_bytes())
    reconcile(inv, reference, enums)
    traces = [library.process_trace(out)]
    meta, _ = library.build(root, "meta", src, metadata=True, record=True, trace=True, types=True)
    require(library.receipt(meta.parent, src, b"SRC3") == (data, reply), "metadata reply mismatch")
    library.consumer(meta, client, expected)
    traces.append(library.process_trace(meta.parent))
    (line,) = [row for row in (out/"metrics").read_text().splitlines() if row.startswith("GPU whole ")]
    info = dict(pair.split("=") for pair in line.split()[2:])
    require(int(info["upload"]) == len(data), line)
    profile = check.profile(out, info, early=True, memory=True, templates=True)
    binary = root/"gpu/client"
    traps = [probe.require_trap(binary, root/f"trap-{i}", symbol)
             for i, symbol in enumerate(inv["mono"].values())]
    name = "choose::<u16>" if enums else "large::{closure#0}"
    probe.patch(binary, root/"zero", inv["mono"][name], trap=False)
    wrong = subprocess.check_output([root/"zero"], timeout=30)
    count = sum(x != y for x, y in zip(expected, wrong))
    require(count, "wrong-result mutation went undetected")
    controls = negatives(root/"rejected", src, obj, inv, reference, data) if enums else []
    return dict(reference=reference, device=inv, source=sha(src.read_bytes()), request=sha(data),
                elf=sha(obj), metadata=sha(meta.read_bytes()), metrics=metrics, traces=traces,
                profile=profile, traps=traps, mismatches=count, controls=controls,
                log=(root/"gpu/stderr").read_text(), sanitizers=harden.replay(out, data, reply))


def main():
    root = check.begin("source-types-")
    results = dict(choose=compare(root/"choose", INSTANCES/"choose.rs", INSTANCES/"choose_client.rs",
                                  check_instances.fixture_values(), True),
                   records=compare(root/"records", HERE/"records.rs", HERE/"client.rs",
                                   records_values(), False))
    (root/"result.json").write_text(json.dumps(results, indent=2))
    for name, result in results.items():
        print(name, len(result["traps"]), "definitions", result["mismatches"], "wrong bytes")


if __name__ == "__main__":
    main()
