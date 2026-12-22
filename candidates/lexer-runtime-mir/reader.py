"""Private LRM1 runtime MIR reader. Takes no compiler inputs or stock answers."""

from functools import lru_cache
import struct
from typing import NamedTuple

MASK = (1 << 32) - 1


def check(ok, why):
    if not ok:
        raise ValueError(why)


class Place(NamedTuple):
    mode: int
    site: int
    ty: tuple
    local: int
    projection: tuple


class Block(NamedTuple):
    op: int
    site: int
    dst: int
    normal: int
    other: int
    unwind: int
    imm: tuple
    params: tuple
    args: tuple
    captures: tuple


class Body(NamedTuple):
    parent: int
    root: int
    kind: int
    entry: int
    argc: int
    locals: tuple
    code: dict


class Reader:
    def __init__(self, raw):
        self.raw = raw
        self.pos, magic = struct.unpack_from("<II", raw, len(raw) - 8)
        self.end = len(raw) - 136
        check(magic == 0x314D524C and 64 <= self.pos < self.end, "LRM1 trailer")
        check(
            raw[:6] == b"\x7fELF\x02\x01"
            and struct.unpack_from("<Q", raw, 40)[0] + 7 * 64 == self.pos,
            "ELF extent",
        )
        h = [2166136261] * 32
        for i, v in enumerate(raw[: self.end]):
            h[i % 32] = ((h[i % 32] ^ v) * 16777619) & MASK
        check(struct.pack("<32I", *h) == raw[self.end : -8], "damaged export")
        self.elf = raw[: self.pos]
        types = {}
        while i := self.get():
            check(i not in types, "duplicate type")
            types[i] = (
                *self.fields(4),
                tuple(self.fields(3) for _ in range(self.get())),
            )

        @lru_cache(None)
        def ty(i):
            check(i in types, ("unknown type", i))
            *s, params = types[i]
            return (*s, tuple((k, ty(v) if k == 1 else v, a) for k, v, a in params))

        self.ty = ty
        pool = {}
        while (i := self.get()) != MASK:
            end = raw.index(0, self.pos, self.end)
            check(i not in pool, "duplicate literal")
            pool[i] = raw[self.pos : end]
            self.pos = end + 1
        self.pool = pool
        self.rows = {}
        self.bodies = {}
        self.scalars = {}
        for owner, parent, root, kind, entry, argc, size in [
            self.fields(7) for _ in range(self.get())
        ]:
            stop = self.pos + size
            check(
                owner not in self.rows
                and kind <= 5
                and bool(kind) == bool(size)
                and stop <= self.end,
                "body extent",
            )
            self.rows[owner] = (parent, root)
            if kind == 5:
                check(not entry and not argc, "scalar header")
                self.scalars[owner] = (ty(self.get()), *self.fields(2))
            elif kind:
                count, blocks = self.fields(2)
                decls = tuple(
                    (self.get(), self.get(), ty(self.get())) for _ in range(count)
                )
                code = {pc: self.block() for pc in range(1, blocks + 1)}
                self.bodies[owner] = Body(parent, root, kind, entry, argc, decls, code)
            check(self.pos == stop, ("body length", owner, self.pos, stop))
        self.attributes = {}
        self.attribute_offset = self.pos
        if self.pos < self.end:
            check(self.raw[self.pos:self.pos + 4] == b"LRA1", "unknown extension")
            self.pos += 4
            for expected in self.rows:
                check(self.pos + 8 <= self.end, "short LRA1")
                owner, packed = struct.unpack_from("<II", raw, self.pos)
                self.pos += 8
                check(owner == expected, "attribute owner")
                if packed == MASK:
                    continue
                count, payload = packed >> 28, packed & 0x0FFF_FFFF
                check(count <= 7 and not payload >> (4 * count), "attribute width")
                values = [(payload >> (4 * j)) & 15 for j in range(count)]
                check(not values or values[0] & 4, "attribute return")
                check(not values or values[-1] & 12 != 12, "attribute padding")
                self.attributes[owner] = values
        check(self.pos == self.end, "trailing data")

    def get(self):
        value = 0
        for shift in range(0, 35, 7):
            check(self.pos < self.end, "short LRM1")
            b = self.raw[self.pos]
            self.pos += 1
            value |= (b & 127) << shift
            if b < 128:
                check(value <= MASK and (not shift or b), "invalid integer")
                return value
        raise ValueError("invalid varint")

    def fields(self, n):
        return tuple(self.get() for _ in range(n))

    def place(self):
        mode, site, ty, local, n = self.fields(5)
        return Place(
            mode, site, self.ty(ty), local, tuple(self.fields(3) for _ in range(n))
        )

    def block(self):
        op, site, dst, normal, other, unwind = self.fields(6)
        check(1 <= op <= 27, ("opcode", op))
        imm = self.fields(
            (0, 0, 2, 3, 1, 1, 1, 1, 1, 3, 1, 0, 3, 1, 3, 2, 0, 0, 0, 0, 3, 0, 3)[min(op, 22)]
        )
        if op == 4:
            imm = (self.pool[imm[0]],)
        if op in (12, 20) or op >= 22:
            imm = (*imm[:2], self.ty(imm[2]) if imm[2] else None)
        params = ()
        if op in (9, 10, 12, 20) or op >= 22:
            params = tuple(
                (k, self.ty(v) if k == 1 else v, a)
                for k, v, a in (self.fields(3) for _ in range(self.get()))
            )
        args = tuple(self.place() for _ in range(self.get()))
        if op == 21:
            check(normal and not (other or unwind or dst or args), "invalid call guard")
        if op == 20:
            check(
                imm[:2] == (2, 2537)
                and len(args) == 1
                and normal
                and not (other or unwind),
                "invalid discriminant",
            )
        captures = ()
        if op == 10:
            captures = tuple(
                (*self.fields(4), *(self.ty(self.get()) for _ in range(3)), self.get())
                for _ in range(self.get())
            )
        return Block(op, site, dst, normal, other, unwind, imm, params, args, captures)
