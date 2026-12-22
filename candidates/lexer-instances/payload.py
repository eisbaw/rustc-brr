"""Decode the LIX1 experiment and check the emitted graph without re-lowering it."""

import struct
from inputs import require

NONE = 2**32 - 1


def decode(raw):
    pos, magic = struct.unpack_from("<II", raw, len(raw) - 8)
    require(magic == 0x3158494C and 0 < pos < len(raw) - 8, "missing LIX1")
    obj = raw[:pos]
    require(
        obj[:6] == b"\x7fELF\x02\x01"
        and struct.unpack_from("<H", obj, 18)[0] == 183
        and struct.unpack_from("<Q", obj, 40)[0] + 7 * 64 == pos
        and struct.unpack_from("<HH", obj, 58) == (64, 7),
        "invalid ELF boundary",
    )
    digest = [2166136261] * 32
    for j, b in enumerate(raw[:-136]):
        digest[j % 32] = ((digest[j % 32] ^ b) * 16777619) & NONE
    require(struct.pack("<32I", *digest) == raw[-136:-8], "damaged export")

    def get():
        nonlocal pos
        value = 0
        for shift in range(0, 35, 7):
            b = raw[pos]
            pos += 1
            value |= (b & 127) << shift
            if b < 128:
                require(value <= NONE, "invalid integer")
                return value
        raise ValueError("invalid varint")

    def params():
        return [(get(), get(), get()) for _ in range(get())]

    types = {}
    while i := get():
        require(i not in types, "duplicate type")
        types[i] = get(), get(), get(), get(), params()
    strings = {}
    while (i := get()) != NONE:
        end = raw.index(0, pos)
        require(i not in strings, "duplicate allocation")
        strings[i] = raw[pos:end]
        pos = end + 1
    rows = [tuple(get() for _ in range(7)) for _ in range(get())]
    bodies = {}
    for owner, parent, root, kind, entry, argc, size in rows:
        stop = pos + size
        code = {}
        while pos < stop:
            pc, op = get(), get()
            mask = raw[pos] + 256 * raw[pos + 1]
            pos += 2
            fields = [(get() - 1) & NONE if mask & (1 << i) else 0 for i in range(14)]
            (
                site,
                dst,
                ty,
                a,
                b,
                extra,
                crate,
                target,
                nxt,
                other,
                unwind,
                flags,
                first,
                count,
            ) = fields
            require(pc not in code and not mask >> 14, "duplicate instruction")
            x = code[pc] = dict(
                op=op,
                site=site,
                dst=dst,
                ty=ty,
                a=a,
                b=b,
                extra=extra,
                crate=crate,
                target=target,
                edges=(nxt, other, unwind),
                flags=flags,
                first=first,
                count=count,
            )
            if op in (1, 16):
                x.update(
                    args=[get() for _ in range(count)], params=params(), callee=get()
                )
            if op == 17:
                x["captures"] = [tuple(get() for _ in range(8)) for _ in range(count)]
        require(pos == stop and bool(kind) == bool(size), ("body length", owner))
        if not kind:
            continue
        require(owner not in bodies and entry in code, ("missing entry", owner, entry))
        visited = set()
        todo = [entry]
        while todo:
            pc = todo.pop()
            if pc in visited:
                continue
            visited.add(pc)
            x = code[pc]
            todo.extend(v for v in x["edges"] if v)
        require(visited == code.keys(), ("unreachable instruction", owner))
        bodies[owner] = dict(
            parent=parent, root=root, kind=kind, entry=entry, arguments=argc, code=code
        )
    require(pos == len(raw) - 136, "trailing data")
    return obj, types, strings, bodies
