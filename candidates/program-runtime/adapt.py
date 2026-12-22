"""Adapt the pinned consumer's static symbol references for the GNU shared control."""

import struct
from runtime import require, ALLOCATORS


def shared_object(raw):
    data = bytearray(raw)

    def get(fmt, pos):
        return struct.unpack_from("<" + fmt, data, pos)

    def put(fmt, pos, *words):
        struct.pack_into("<" + fmt, data, pos, *words)

    require(
        data[:6] == b"\x7fELF\x02\x01" and get("HH", 16) == (1, 183), "AArch64 ET_REL"
    )
    (shoff,) = get("Q", 40)
    size, n, shstr = get("HHH", 58)
    require(
        size == 64 and n == 11 and shstr < n and shoff + size * n <= len(data),
        "section table",
    )
    sections = [get("IIQQQQIIQQ", shoff + i * size) for i in range(n)]

    def string(table, at):
        off, length = sections[table][4:6]
        require(at < length and off + length <= len(data), "ELF string")
        return data[off + at : data.index(0, off + at, off + length)].decode()

    byname = {string(shstr, sh[0]): sh for sh in sections}
    text = byname[".text"]
    sym = byname[".symtab"]
    rel = byname[".rela.text"]
    require(
        sections[rel[6]] == sym
        and sections[rel[7]] == text
        and sym[9] == rel[9] == 24
        and not (sym[5] % 24 or rel[5] % 24),
        "relocations",
    )

    def entries(section):
        return range(section[4], section[4] + section[5], 24)

    symbols = [get("IBBHQQ", at) for at in entries(sym)]
    names = [string(sym[6], s[0]) for s in symbols]
    # The consumer defines allocation wrappers which call private std functions.
    # Preserve the wrapper instructions and all references by symbol index.
    # Hide the wrappers and import the equivalent std entry points instead.
    allocators = {}
    for op in ALLOCATORS:

        def find(prefix):
            (index,) = [
                i
                for i, name in enumerate(names)
                if name.endswith("___" + prefix + "_" + op)
            ]
            return index

        shim = find("rust")
        target = find("rdl")
        require(
            symbols[shim][1] == symbols[target][1] == 18
            and symbols[shim][3] == rel[7]
            and symbols[target][3] == 0,
            "allocation ABI",
        )
        allocators[names[target]] = names[shim]
        # The old private name belongs to the local hidden shim after swapping.
        put("I", sym[4] + shim * 24, symbols[target][0])
        put("B", sym[4] + shim * 24 + 5, 2)
        put("I", sym[4] + target * 24, symbols[shim][0])

    # The address of an imported formatting function needs a GOT load.
    # Match the entire pair, including symbol, registers and addends.
    high = {}
    low = {}
    for at in entries(rel):
        pc, kind, index, add = get("QIIq", at)
        if symbols[index][3] or kind == 283:
            continue
        require(
            kind in (275, 277) and add == 0 and pc % 4 == 0 and pc + 4 <= text[5],
            "foreign reference",
        )
        key = (pc if kind == 275 else pc - 4, index)
        table = high if kind == 275 else low
        require(key not in table, "duplicate address relocation")
        table[key] = at
    require(high and high.keys() == low.keys(), "unmatched ADRP/ADD")
    for (pc, index), at in high.items():
        first, second = get("II", text[4] + pc)
        reg = first & 31
        require(
            reg < 31
            and first == 0x90000000 | reg
            and second == 0x91000000 | reg << 5 | reg,
            "unrecognized address pair",
        )
        put("I", at + 8, 311)
        put("I", low[pc, index] + 8, 312)
        put("I", text[4] + pc + 4, 0xF9400000 | reg << 5 | reg)
    return bytes(data), allocators, [(pc, names[i]) for pc, i in high]
