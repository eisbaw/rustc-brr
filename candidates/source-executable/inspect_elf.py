"""Independent final ELF and complete direct call graph check for SRC6."""

from collections import Counter
import re
import struct


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def branch_target(address, word):
    require(word >> 26 == 0b100101, ("expected BL", address, word))
    return address + (((word & 0x3FFFFFF) ^ 0x2000000) - 0x2000000) * 4


def inspect(raw, source, crate, *, offsets=None):
    (
        ident,
        kind,
        machine,
        _,
        entry,
        phoff,
        shoff,
        _,
        _,
        phsize,
        phnum,
        shsize,
        shnum,
        labels,
    ) = struct.unpack_from("<16sHHIQQQIHHHHHH", raw)
    require(
        ident[:7] == b"\x7fELF\x02\x01\x01"
        and (kind, machine, phsize, phnum, shsize, shnum) == (2, 183, 56, 2, 64, 5),
        "ELF",
    )

    def segment(i):
        return struct.unpack_from("<IIQQQQQQ", raw, phoff + phsize * i)

    load, stack = segment(0), segment(1)
    base = load[3]
    require(
        load[0:3] == (1, 5, 0)
        and load[5] == load[6] <= len(raw)
        and load[7] >= 4096
        and not base % load[7]
        and stack[0] == 0x6474E551
        and stack[1] == 6,
        "load policy",
    )

    def section(i):
        require(0 <= i < shnum, i)
        s = struct.unpack_from("<IIQQQQIIQQ", raw, shoff + shsize * i)
        require(s[4] + s[5] <= len(raw), s)
        return s

    def text(table, start):
        require(0 <= start < table[5], start)
        pos = table[4] + start
        return raw[pos : raw.index(b"\0", pos, table[4] + table[5])].decode()

    names = section(labels)
    rows = {text(names, section(i)[0]): section(i) for i in range(shnum)}
    require(set(rows) == {"", ".text", ".strtab", ".symtab", ".shstrtab"}, rows.keys())
    code = rows[".text"]
    require(
        code[1:4] == (1, 6, entry)
        and entry == base + code[4]
        and code[4] + code[5] <= load[5]
        and not entry % 4,
        "entry",
    )
    symbols = rows[".symtab"]
    require(
        symbols[1] == 2
        and symbols[9] == 24
        and not symbols[5] % 24
        and section(symbols[6]) == rows[".strtab"],
        "symbol table",
    )
    functions = {}
    prefix = f"g{len(crate):02}{crate}_"
    for off in range(symbols[4] + 24, symbols[4] + symbols[5], 24):
        name, info, _, idx, start, size = struct.unpack_from("<IBBHQQ", raw, off)
        symbol = text(rows[".strtab"], name)
        require(
            symbol.startswith(prefix)
            and info & 15 == 2
            and section(idx) == code
            and size
            and entry < start < start + size <= entry + code[5]
            and not (start | size) & 3
            and start not in functions,
            symbol,
        )
        functions[start] = (symbol[len(prefix) :], size)
    names = set(re.findall(r"(?m)^(?:pub )?fn (\w+)\(", source)) - {"main"}
    require(
        len(names) == len(functions) and {n for n, _ in functions.values()} == names,
        "function inventory",
    )
    entry_call = entry + 4

    def instruction(at):
        return struct.unpack_from("<I", raw, at - base)[0]

    target = branch_target(entry_call, instruction(entry_call))
    (main,) = re.findall(r'println!\("\{\}", (\w+)\(', source)
    require(functions[target][0] == main, "entry target")
    prior = entry + 128
    edges = {}
    for start, (name, size) in sorted(functions.items()):
        require(prior == start, ("code boundary", name, prior, start))
        prior = start + size
        if offsets is not None:
            offsets[name] = (start - base, size)
        children = []
        for at in range(start, prior, 4):
            w = instruction(at)
            if w >> 26 == 0b100101:
                dst = branch_target(at, w)
                require(dst in functions, ("bad BL", name, at, dst))
                children.append(functions[dst][0])
        edges[name] = children
    require(prior == entry + code[5], "trailing code")
    reached = set()
    todo = [main]
    while todo:
        n = todo.pop()
        if n not in reached:
            reached.add(n)
            todo.extend(edges[n])
    if main == "model0":
        for n in names:
            i = int(n[5:])
            children = (
                [f"model{2 * i + 1}", f"model{2 * i + 2}"]
                if 2 * i + 1 < len(names)
                else []
            )
            require(
                Counter(edges[n]) == Counter(children),
                ("call tree", n, edges[n], children),
            )
    if main == "shop":
        expected = {
            "shop": ["audit"],
            "audit": ["requested", "minimum", "minimum"],
            "minimum": [],
            "requested": [],
        }
        require(
            {n: Counter(es) for n, es in edges.items()}
            == {n: Counter(es) for n, es in expected.items()},
            "inventory calls",
        )
    require(reached == names, "unreachable functions")
    return dict(
        entry=entry,
        entry_call=entry_call - base,
        target=target - base,
        functions=len(names),
        reached=len(reached),
        calls=sum(map(len, edges.values())),
        text=code[5],
        bytes=len(raw),
    )
