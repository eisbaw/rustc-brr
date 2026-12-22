"""Match stock per-function LLVM intervals to reachable CUDA-generated text."""

from collections import defaultdict
import json
import re
import struct
import subprocess


def union(spans):
    end = total = 0
    for a, b in sorted(spans):
        total += max(0, b - max(a, end))
        end = max(b, end)
    return total


def whole_text(raw, folder, owners, addresses, device, loads, exe, base):
    """Reconstruct the only two external BL relocations in the frozen lexer."""
    expected = bytearray(device)
    relocs = subprocess.check_output(["readelf", "-rW", folder / "native.o"], text=True)
    targets = {"front_xid_start", "front_xid_continue"}
    for line in relocs.splitlines():
        if "R_AARCH64_" not in line:
            continue
        offset, _, kind, _, name, sign, addend = line.split()
        raw.require(
            kind == "R_AARCH64_CALL26"
            and name in targets
            and (sign, addend) == ("+", "0"),
            line,
        )
        targets.remove(name)
        offset = int(offset, 16)
        delta = addresses[name][0] - (base + offset)
        raw.require(
            0 <= offset < len(device)
            and offset % 4 == delta % 4 == 0
            and -(1 << 27) <= delta < (1 << 27)
            and struct.unpack_from("<I", device, offset)[0] >> 26 == 0b100101,
            line,
        )
        struct.pack_into(
            "<I", expected, offset, 0x94000000 | ((delta // 4) & 0x3FFFFFF)
        )
    raw.require(not targets, targets)
    at = 0
    for i, b in enumerate(owners, 1):
        addr, size = addresses[f"raw_{i:03}"]
        raw.require(
            b["symbol"]
            and size == b["words"] * 4 > 0
            and addr - base == b["word"] * 4 == at,
            b["path"],
        )
        at += size
    raw.require(at == len(device), at)
    (pos,) = [
        off + base - lo for lo, hi, off in loads if lo <= base and base + at <= hi
    ]
    raw.require(exe[pos : pos + at] == expected, "linked module text drift")
    return dict(owners=len(owners), bytes=at, sha256=raw.sha(bytes(expected)))


def linked(raw, folder, row):
    """Check all direct calls, then compare linked symbol bytes with the device ELF."""
    product = json.loads((folder / "product.json").read_text())
    owners = product["owners"]
    entry = "tokenize" if "tokenize" in row["bindings"] else "first_token"
    stack = [
        int(row["bindings"][key].split("_")[1])
        for key in (entry, *row.get("additional_roots", ()))
    ]
    seen = set()
    while stack:
        i = stack.pop()
        if i in seen:
            continue
        seen.add(i)
        b = owners[i - 1]
        raw.require(b["symbol"] and b["words"], b["path"])
        if b["ir"][0][0] == 80:
            stack.extend(x[4] for x in b["ir"] if x[0] == 15)
    addresses = {}
    lines = subprocess.check_output(
        ["nm", "-S", "--defined-only", folder / "probe"], text=True
    )
    for line in lines.splitlines():
        if " raw_" in line or (row.get("whole_module") and " front_xid_" in line):
            address, size, kind, name = line.split()
            raw.require(kind == "T" and name not in addresses, line)
            addresses[name] = (int(address, 16), int(size, 16))
    exe = (folder / "probe").read_bytes()
    phoff = struct.unpack_from("<Q", exe, 32)[0]
    stride, count = struct.unpack_from("<HH", exe, 54)
    loads = []
    for i in range(count):
        kind, flags, off, va, _, size = struct.unpack_from(
            "<IIQQQQ", exe, phoff + i * stride
        )
        if kind == 1 and flags & 1:
            loads.append((va, va + size, off))
    device = (folder / "native.o").read_bytes()[-product["words"] * 4 :]
    result = {}
    bases = set()
    for name, symbol in row["bindings"].items():
        i = int(symbol.split("_")[1])
        b = owners[i - 1]
        key = b["path"] if b["kind"] in ("Fn", "Closure") else b["name"]
        raw.require(i in seen and key == name, name)
        addr, n = addresses[symbol]
        start = b["word"] * 4
        bases.add(addr - start)
        (pos,) = [
            off + addr - lo for lo, hi, off in loads if lo <= addr and addr + n <= hi
        ]
        code = exe[pos : pos + n]
        raw.require(n == 4 * b["words"] and code == device[start : start + n], name)
        result[name] = dict(address=addr, bytes=n, sha256=raw.sha(code))
    raw.require(len(bases) == 1, "direct call offsets changed")
    if row.get("whole_module"):
        row["linked_module"] = whole_text(
            raw, folder, owners, addresses, device, loads, exe, bases.pop()
        )
    return result


def summarize(raw, events, symbols):
    # The LLVM module pass encloses function passes. Restrict the denominator
    # to individually named functions and union nested/overlapping intervals.
    by_func = defaultdict(list)
    module = []
    for e in events:
        if e["ph"] != "X":
            continue
        span = (e["ts"], e["ts"] + e["dur"])
        if e["name"] in ("LLVM_module_optimize", "LLVM_module_codegen_emit_obj"):
            module.append(span)
        if e.get("cat") != "LLVM Pass":
            continue
        label = e.get("args", {}).get("arg0", "")
        if "::" in label:
            by_func[label].append(span)
    ranked = []
    matched = []
    for label, spans in by_func.items():
        name = label.split("::")[-1]
        belongs = re.fullmatch(
            r"(?:<rustc_lexer\[[0-9a-f]+\]::cursor::Cursor>|rustc_lexer\[[0-9a-f]+\])::\w+",
            label,
        )
        module_match = re.fullmatch(r"rustc_lexer\[[0-9a-f]+\]::(unescape::\w+)", label)
        if module_match:
            name = module_match[1]
            belongs = module_match
        hit = name if belongs and name in symbols else None
        if hit:
            matched.extend(spans)
        ranked.append(dict(function=label, us=union(spans), device=hit))
    ranked.sort(key=lambda x: -x["us"])
    raw.require(ranked and ranked[0]["device"] and union(module) > 0, ranked[:3])
    return dict(
        llvm_module_us=union(module),
        named_us=union(s for spans in by_func.values() for s in spans),
        matched_us=union(matched),
        ranked=ranked,
    )


def profile(raw, folder, row, xid):
    symbols = linked(raw, folder, row)
    root = folder / "stock"
    root.mkdir()
    flags = [
        raw.control.RUSTC,
        "--edition=2018",
        "--crate-type=rlib",
        "--crate-name=rustc_lexer",
        "-O",
        "-Cembed-bitcode=no",
        "--emit=obj",
        "--cap-lints=allow",
        "--extern",
        f"unicode_xid={xid}",
        folder / "src/lib.rs",
    ]
    crox = raw.ROOT / "runs/measureme/target/release/crox"
    runs = []
    for i in range(3):
        path = root / str(i)
        path.mkdir()
        _, elapsed = raw.stock(
            path,
            "compile",
            flags + ["-Zself-profile=.", "-Zself-profile-events=default,args,llvm"],
        )
        raw.stock(path, "events", [crox, "--dir", ".", "--minimum-duration", "0"])
        events = json.loads((path / "chrome_profiler.json").read_text())
        timing = summarize(raw, events, symbols)
        runs.append(dict(wall_ns=elapsed, **timing))
        print(
            "LLVM profile",
            timing["llvm_module_us"],
            timing["matched_us"],
            timing["named_us"],
            timing["ranked"][0],
        )
    raw.require(
        row["sources"] == [raw.sha(f) for f in raw.inputs(folder / "src")], folder
    )
    return dict(symbols=symbols, runs=runs)
