"""Untimed GPU7 program audit. Inputs are the fork inventory, request, object and unstripped executable."""

from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import json
import re
import struct
import sys

BASE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BASE / "source-programs"), str(BASE / "source-cargo")]
import native_owner as native

NONE = 0xFFFFFFFF
CALLS = {
    35: "assert",
    36: "drop",
    41: "invoke",
    42: "resume",
    43: "entry",
    44: "allocator",
}


def check(condition, *message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def placements(lines):
    """Preserve duplicate internal placements until after the rustc comparison."""
    original, emitted, groups = {}, {}, {}
    for line in lines:
        if line.startswith("MONO_ITEM fn "):
            key, units = line.removeprefix("MONO_ITEM ").rsplit(" @@ ", 1)
            check(key not in original, "ambiguous verbose mono key", key)
            original[key] = sorted(units.split())
        elif line.startswith("GPU7_CGU\t"):
            _, unit = line.split("\t")
            check(unit not in groups, "duplicate CGU", unit)
            groups[unit] = []
        elif line.startswith("GPU7_MONO\t"):
            _, unit, linkage, symbol, key = line.split("\t")
            check(
                unit in groups and linkage in ("Internal", "External"),
                "placement",
                line,
            )
            groups[unit].append(symbol)
            row = emitted.setdefault(symbol, dict(key=key, linkage=linkage, cgus=[]))
            check(
                (key, linkage) == (row["key"], row["linkage"])
                and unit not in row["cgus"]
                and (linkage == "Internal" or not row["cgus"]),
                "conflicting symbol",
                symbol,
            )
            row["cgus"].append(unit)
        else:
            raise ValueError(("unknown inventory line", line))
    reconstructed = {
        row["key"]: sorted(f"{unit}[{row['linkage']}]" for unit in row["cgus"])
        for row in emitted.values()
    }
    check(
        groups
        and emitted
        and len(emitted) == len(reconstructed)
        and original == reconstructed,
        "CGU/mono mismatch",
    )
    return groups, emitted


class Packet:
    """Decode the little-endian wire table including its pre-sort symbol indices."""

    def __init__(self, path):
        self.raw = path.read_bytes()
        check(sys.byteorder == "little", "GPU7 requires a little-endian reader")
        self.w = w = memoryview(self.raw).cast("I")
        magic, size, count, ops, flags, self.local = w[:6]
        self.cgus = flags & 0x7FFFFFFF
        check(
            magic == 0x37555047
            and flags >> 31
            and size == len(w)
            and 0 < count <= 1024,
            "GPU7 header",
        )
        slots = 512 if count <= 512 else 1024
        order = w[6 + 12 * slots : 6 + 12 * slots + count]
        check(sorted(order) == list(range(count)), "unordered symbol key")
        items = {}
        for i in range(count):
            d = w[6 + 12 * i : 18 + 12 * i]
            name = self.raw[4 * d[1] : 4 * d[1] + d[2]]
            check(
                len(name) == d[2]
                and len(name) > 1
                and name.endswith(b"\0")
                and name.count(0) == 1,
                "bad symbol",
                i,
            )
            symbol = name[:-1].decode()
            check(d[0] in (1, 2, 3) and symbol not in items, "bad item", symbol)
            items[symbol] = d
        self.items = items
        symbols = list(items)
        self.keys = [symbols[i] for i in order]
        personality, lsda, panic = (
            self.keys[i] for i in w[6 + 13 * slots : 9 + 13 * slots]
        )
        check(
            (personality, lsda) == (".Lpersonality", ".Llsda")
            and "panic_in_cleanup" in panic,
            "unwind header",
        )
        self.panic = panic
        check(
            sum(d[5] for d in items.values() if d[0] == 1) == ops, "instruction count"
        )

    def codes(self, ret, n, start):
        check(start + n * 6 <= len(self.w), "argument descriptors")
        return [ret, *self.w[start : start + n * 6 : 6]]

    def signature(self, d):
        ret, start = self.w[d[11] + d[7] : d[11] + d[7] + 2]
        return self.codes(ret, d[8], start)

    def calls(self, d):
        for pc in range(d[5]):
            at = d[4] + 20 * pc
            op = self.w[at : at + 20]
            check(len(op) == 20, "truncated instruction")
            if op[0] not in CALLS or (op[0] == 44 and op[4] == NONE):
                continue
            kind = CALLS[op[0]]
            target = self.keys[op[4]] if op[4] != NONE else None
            event = dict(pc=pc, kind=kind, target=target, unwind=None)
            if kind == "invoke":
                event["abi"] = self.codes(op[1], op[2], op[10])
                if target is None:
                    event["vtable_slot"] = op[11]
            elif kind == "entry":
                event["main"] = self.keys[op[2]]
            elif kind == "resume":
                check(target == "_Unwind_Resume", "resume target")
            if op[0] in (35, 36, 41) and op[14]:
                if op[14] >> 31:
                    event["unwind"] = (
                        self.panic if op[14] == NONE else self.keys[op[14] & 0x7FFFFFFF]
                    )
                else:
                    check(op[14] <= d[10], "invalid cleanup block")
                    event["unwind"] = op[14] - 1
            yield event


def symbol_table(obj, packet, owner, mono):
    table = native.control.output("readelf", "-sW", obj)
    entries = [
        f
        for line in table.splitlines()
        if len(f := line.split()) == 8 and f[0][:-1].isdigit()
    ]
    check(len(entries) == len(packet.items), "ELF table size")
    offsets, data = {}, {}
    for i, ((name, d), fields) in enumerate(
        zip(packet.items.items(), entries, strict=True)
    ):
        index, value, size, kind, bind, vis, section, symbol = fields
        at = int(value, 16)
        local = i < packet.local
        check(
            int(index[:-1]) == i + 1
            and name == symbol
            and bind == ("LOCAL" if local else "GLOBAL")
            and vis == {0: "DEFAULT", 2: "HIDDEN", 3: "PROTECTED"}[d[3]],
            "ELF identity",
            name,
        )
        if d[0] == 1:
            check(
                kind == "FUNC"
                and section == "1"
                and (at, int(size))
                == (owner.functions[name][0], len(owner.functions[name][1])),
                "function extent",
                name,
            )
            check(
                local == (name in mono and mono[name]["linkage"] == "Internal"),
                "linkage",
                name,
            )
        elif d[0] == 3:
            check(
                section == "UND" and kind == ("TLS" if d[7] else "FUNC"),
                "import type",
                name,
            )
        else:
            check(
                local
                and kind == "OBJECT"
                and int(size) == d[5]
                and section == ("10" if name == ".Llsda" else "2"),
                "constant extent",
                name,
            )
            if name == ".Llsda":
                continue
            offsets[name] = at
            check(
                owner.constants[at : at + d[5]]
                == packet.raw[4 * d[4] : 4 * d[4] + d[5]],
                "constant bytes",
                name,
            )
            for k in range(d[7]):
                pos = d[8] + 4 * k
                off, key, lo, hi = packet.w[pos : pos + 4]
                check(
                    off + 8 <= d[5] and at + off not in data, "constant pointer", name
                )
                data[at + off] = ("R_AARCH64_ABS64", packet.keys[key], lo + (hi << 32))
    check(data == owner.reloc[".rela.data.rel.ro"], "allocation targets")
    return offsets


def call_sites(obj, owner, packet, mono):
    """Align the request's calls with emitted LSDA ranges, BL targets and cleanup branches."""
    _, frame = native.section(obj, ".eh_frame")
    _, lsda = native.section(obj, ".gcc_except_table")
    text = owner.reloc[".rela.text"]
    entries = owner.reloc[".rela.eh_frame"]
    functions, seen = {}, set()

    def direct(at, symbol):
        check(
            text.get(at) == ("R_AARCH64_CALL26", symbol, 0) and at not in seen,
            "wrong direct call",
            at,
            symbol,
            text.get(at),
        )
        seen.add(at)

    offset = 28
    while offset < len(frame):
        name = entries[offset + 8][1]
        cursor = entries[offset + 17][2]
        offset += 4 + struct.unpack_from("<I", frame, offset)[0]
        a, b, c = lsda[cursor + 3 : cursor + 6]
        size = (a & 127) | ((b & 127) << 7) | (c << 14)
        ranges = struct.iter_unpack("<IIIB", lsda[cursor + 6 : cursor + 6 + size])
        start, body = owner.functions[name]
        calls = list(packet.calls(packet.items[name]))
        blocks = {}
        for call, (pc, _, pad, _) in zip(calls, ranges, strict=True):
            target = call["target"]
            call.update(instruction=pc, pad=pad)
            if target is None:
                check(
                    struct.unpack_from("<I", body, pc)[0] == 0xD63F01C0,
                    "missing indirect call",
                    name,
                    pc,
                )
            else:
                direct(start + pc, target)
                if target in mono and "abi" in call:
                    check(
                        call["abi"] == mono[target]["abi"],
                        "local ABI mismatch",
                        name,
                        call,
                    )
            unwind = call["unwind"]
            check(bool(pad) == (unwind is not None), "wrong landing pad", name, pc)
            if not pad:
                continue
            first, second = struct.unpack_from("<II", body, pad)
            if isinstance(unwind, str):
                direct(start + pad, unwind)
                check(
                    second == 0xD4200000
                    and any(
                        s in unwind for s in ("panic_in_cleanup", "panic_cannot_unwind")
                    ),
                    "abort landing pad",
                    name,
                    pad,
                )
            else:
                # STUR x0,[sp,#40] saves the exception before B cleanup.
                dest = pad + 4 + 4 * (((second & 0x3FFFFFF) ^ 0x2000000) - 0x2000000)
                check(
                    first == 0xF80283E0
                    and second >> 26 == 5
                    and 0 <= dest < len(body)
                    and blocks.setdefault(unwind, dest) == dest,
                    "cleanup branch",
                    name,
                    call,
                    hex(first),
                    hex(second),
                )
                call["cleanup_offset"] = dest
        functions[name] = calls
    check(
        seen == {i for i, r in text.items() if r[0] == "R_AARCH64_CALL26"},
        "unaccounted direct call",
    )
    return functions


def adapters(owner, calls, mono):
    runtime = {}
    alloc = {"alloc", "alloc_zeroed", "realloc", "dealloc"}
    for symbol in sorted(owner.names - mono.keys()):
        events = calls[symbol]
        if symbol == "main":
            (event,) = events
            start, body = owner.functions[symbol]
            addresses = [
                r
                for at, r in owner.reloc[".rela.text"].items()
                if start <= at < start + len(body)
                and r[0] == "R_AARCH64_ADR_PREL_PG_HI21"
            ]
            check(
                event["kind"] == "entry"
                and "10lang_start" in event["target"]
                and event["main"].endswith("8compiler4main")
                and event["main"] in mono
                and event["target"] in mono
                and addresses == [("R_AARCH64_ADR_PREL_PG_HI21", event["main"], 0)],
                "runtime entry point",
                symbol,
            )
            runtime[symbol] = "entry"
        else:
            _, method = symbol.rsplit("___rust_", 1)
            if method == "no_alloc_shim_is_unstable_v2":
                check(not events, "marker has calls", symbol)
            else:
                (event,) = events
                check(
                    method in alloc
                    and event["kind"] == "allocator"
                    and event["target"].endswith("___rdl_" + method),
                    "allocator forwarding",
                    symbol,
                )
            runtime[symbol] = method
    check(
        len(runtime) == 6
        and set(runtime.values()) == alloc | {"entry", "no_alloc_shim_is_unstable_v2"},
        "runtime coverage",
    )
    return runtime


def addresses(binary):
    """Resolve AArch64 PLT entries from their loaded GOT slots, also on x86 hosts."""
    targets, got, relative = defaultdict(set), {}, {}
    for line in native.control.output("nm", "--defined-only", binary).splitlines():
        fields = line.split()
        if len(fields) == 3:
            targets[fields[2]].add(int(fields[0], 16))
    for line in native.control.output("readelf", "-rW", binary).splitlines():
        fields = line.split()
        if fields[2:3] == ["R_AARCH64_JUMP_SLOT"]:
            got[int(fields[0], 16)] = fields[4].split("@")[0]
        if fields[2:3] == ["R_AARCH64_RELATIVE"]:
            relative[int(fields[0], 16)] = int(fields[-1], 16)
    addr, plt = native.section(binary, ".plt")
    for off in range(32, len(plt), 16):
        adr, ldr, add, br = struct.unpack_from("<4I", plt, off)
        mask = ~(4095 << 10)
        check(
            adr & 0x9F00001F == 0x90000010
            and ldr & mask == 0xF9400211
            and add & mask == 0x91000210
            and br == 0xD61F0220,
            "unexpected PLT",
            off,
        )
        pages = ((adr >> 29) & 3) | (((adr >> 5) & 0x7FFFF) << 2)
        address = (
            ((addr + off) & ~4095)
            + 4096 * ((pages ^ 0x100000) - 0x100000)
            + 8 * ((ldr >> 10) & 4095)
        )
        check(address & 4095 == (add >> 10) & 4095, "invalid GOT offset", off)
        targets[got.pop(address)].add(addr + off)
    check(not got, "unresolved PLT")
    return targets, relative


def one(targets, symbol):
    check(
        len(targets[symbol]) == 1,
        "missing or ambiguous definition",
        symbol,
        sorted(targets[symbol]),
    )
    return next(iter(targets[symbol]))


def linked_frames(obj, binary, owner, targets):
    """Anchor on the first linked FDE address. Derive and verify discarded local symbols."""
    addr, frames = native.section(binary, ".eh_frame")
    _, original = native.section(obj, ".eh_frame")
    reloc = owner.reloc[".rela.eh_frame"]

    def pointer(off):
        return addr + off + struct.unpack_from("<i", frames, off)[0]

    candidates = [
        m.start()
        for m in re.finditer(re.escape(original[:19]), frames)
        if pointer(m.start() + 36) == one(targets, reloc[36][1])
    ]
    check(len(candidates) == 1, "missing or duplicate FDE witness", candidates)
    (pos,) = candidates
    targets[".Lpersonality"] = {pointer(pos + 19)}
    targets[".Llsda"] = {pointer(pos + 45)}
    adjusted = bytearray(original)
    for off, (_, symbol, delta) in reloc.items():
        struct.pack_into(
            "<i", adjusted, off, one(targets, symbol) + delta - (addr + pos + off)
        )
    check(frames[pos : pos + len(original)] == adjusted, "linked FDE changed")
    _, original = native.section(obj, ".gcc_except_table")
    addr, table = native.section(binary, ".gcc_except_table")
    pos = one(targets, ".Llsda") - addr
    check(
        pos >= 0 and table[pos : pos + len(original)] == original, "linked LSDA changed"
    )


def linked(obj, binary, owner, offsets):
    links = native.code(binary, owner.names, owner.functions)
    targets, relative = addresses(binary)
    addr, text = native.section(binary, ".text")
    start = links["main"][0] - owner.functions["main"][0]
    for symbol, (at, body) in links.items():
        original, raw = owner.functions[symbol]
        check(at == original + start and len(raw) == len(body), "linked extent", symbol)
        targets[symbol] = {addr + at}
    linked_frames(obj, binary, owner, targets)
    origin = one(targets, ".Lpersonality") - offsets[".Lpersonality"]
    for symbol, offset in offsets.items():
        targets[symbol] = {origin + offset}
    data_addr, constants = native.section(binary, ".data.rel.ro")
    data = bytearray(owner.constants)
    for offset, (_, symbol, delta) in owner.reloc[".rela.data.rel.ro"].items():
        value = one(targets, symbol) + delta
        check(
            relative.get(origin + offset) == value, "wrong PIE pointer", symbol, offset
        )
        struct.pack_into("<Q", data, offset, value)
    pos = origin - data_addr
    check(
        pos >= 0 and constants[pos : pos + len(data)] == data,
        "linked constants changed",
    )
    reloc = owner.reloc[".rela.text"]
    final = bytearray(text[start : start + len(owner.original)])
    expected = bytearray(owner.original)
    for i in reloc:
        expected[i : i + 4] = final[i : i + 4]
    check(expected == final, "linked instruction changed")
    native.verify_relocations(
        binary, owner.original, final, targets, reloc, addr + start
    )
    # Negative control in memory. Flip one immediate bit without changing the BL opcode.
    first = next(i for i, r in reloc.items() if r[0] == "R_AARCH64_CALL26")
    final[first] ^= 1
    try:
        native.verify_relocations(
            binary, owner.original, final, targets, reloc, addr + start
        )
    except Exception as error:
        if "substituted call target" not in str(error):
            raise
    else:
        raise ValueError("undetected BL substitution")
    return targets


def imported(packet, owner, calls, targets, *, original_mir=False):
    """Report wire ABI codes on normal invocations. Runtime and address uses have no invoke record."""
    imports = {}
    uses = Counter(
        name for table in owner.reloc.values() for _, name, _ in table.values()
    )
    for name, d in packet.items.items():
        if d[0] != 3:
            continue
        direct = [e for events in calls.values() for e in events if e["target"] == name]
        codes = {tuple(e["abi"]) for e in direct if "abi" in e}
        check(uses[name] and len(codes) <= 1, "unreferenced or conflicting ABI", name)
        imports[name] = dict(
            address=one(targets, name),
            references=uses[name],
            tls=bool(d[7]),
            abi=list(codes.pop()) if codes else None,
            calls=dict(Counter(e["kind"] for e in direct)),
        )
    check(
        {"rust_eh_personality", "_Unwind_Resume", packet.panic} <= imports.keys()
        and any("lang_start_internal" in s for s in imports),
        "runtime imports",
    )
    # Pinned lexer API. 0x8808 is a scalar pair, 0xffff an indirect result,
    # 0x10001 a one-byte boolean. Each list starts with the return descriptor.
    public = {s: r["abi"] for s, r in imports.items() if s.startswith("gpu_rust_")}
    if original_mir:
        check(public == {"gpu_rust_62": [0xFFFF, 0x8808]}, "LRM1 first_token ABI", public)
        check(
            not any(s.endswith("11rustc_lexer11first_token") for s in imports),
            "unexpected stock first_token",
        )
    elif public:
        check(
            public
            == {
                "gpu_rust_63": [0x8808, 0x8808],
                "gpu_rust_65": [0xFFFF, 8],
                "gpu_rust_229": [0x10001, 8, 8],
            },
            "lexer ABI",
            public,
        )
    else:
        (lexer,) = [
            r for s, r in imports.items() if s.endswith("11rustc_lexer11first_token")
        ]
        check(lexer["abi"] == [0xFFFF, 0x8808], "stock lexer ABI")
    return imports


def verify(folder: Path, obj: Path, binary: Path, mono: Path, *, original_mir=False) -> dict:
    """Verify one diagnostic compile of the pinned four-package compiler."""
    check(
        folder.is_dir() and not any(folder.iterdir()),
        "expected empty manifest directory",
        folder,
    )
    lines = mono.read_text().splitlines()
    units, instances = placements(lines)
    idx = next(i for i, s in enumerate(lines) if s.startswith("GPU7_MONO\t"))
    try:
        placements(lines[:idx] + lines[idx + 1 :])
    except ValueError as error:
        if "CGU/mono mismatch" not in str(error):
            raise
    else:
        raise ValueError("undetected missing placement")
    request = mono.with_suffix(".gpu7")
    packet = Packet(request)
    owner = native.Ownership(obj)
    check(
        packet.cgus == len(units)
        and packet.keys[: len(instances)]
        == sorted(instances, key=lambda s: (instances[s]["linkage"] != "Internal", s)),
        "CGU count or instance identity",
    )
    check(
        instances.keys()
        <= owner.names
        == {s for s, d in packet.items.items() if d[0] == 1},
        "missing or extra GPU definitions",
    )
    for name, row in instances.items():
        row["abi"] = packet.signature(packet.items[name])
    offsets = symbol_table(obj, packet, owner, instances)
    unwind = native.unwind(obj, owner.functions, owner.reloc)
    calls = call_sites(obj, owner, packet, instances)
    runtime = adapters(owner, calls, instances)
    targets = linked(obj, binary, owner, offsets)
    imports = imported(packet, owner, calls, targets, original_mir=original_mir)
    report = dict(
        cgus=len(units),
        placements=sum(map(len, units.values())),
        functions=len(instances),
        units=units,
        mono=instances,
        runtime=runtime,
        imports=imports,
        unwind=unwind,
        calls=calls,
        addresses={s: one(targets, s) for s in packet.items},
        relocations={
            sec: {str(i): list(row) for i, row in table.items()}
            for sec, table in owner.reloc.items()
        },
        sha256=dict(
            inventory=digest(mono),
            request=digest(request),
            obj=digest(obj),
            binary=digest(binary),
        ),
        rejected=["missing placement", "retargeted linked BL"],
        limits=[
            "Wire ABI descriptors are call-site evidence. Address-only imports carry no ABI.",
            "Cleanup addresses are range and consistency checked. No independent IR block map.",
            "Indirect calls retain the encoded slot. Dynamic receiver resolution is unproven.",
        ],
    )
    (folder / "manifest.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n"
    )
    return report
