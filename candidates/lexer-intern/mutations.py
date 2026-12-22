"""Reseal well-framed private MIR with deliberately wrong semantic identities."""

from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lexer-runtime-mir"))
from reader import Reader, check


class Located(Reader):
    def __init__(self, raw):
        self.parents = {}
        self.cleanups = []
        super().__init__(raw)

    def fields(self, n):
        if n not in (6, 7):
            return super().fields(n)
        positions = []
        values = []
        for _ in range(n):
            positions.append(self.pos)
            values.append(self.get())
        if n == 7:
            self.parents[values[0]] = positions[1]
        elif values[0] == 12 and 0 < values[-1] < 128:
            self.cleanups.append(positions[-1])
        elif values[0] == 22 and values[-1] == 0:
            self.cleanups.append(positions[-1])
        return tuple(values)


def reseal(raw, edits):
    buf = bytearray(raw)
    for pos, value in edits.items():
        check(
            buf[pos] != value and buf[pos] < 128 and value < 128, "equal-width mutation"
        )
        buf[pos] = value
    lanes = [2166136261] * 32
    for i, b in enumerate(buf[:-136]):
        lanes[i % 32] = ((lanes[i % 32] ^ b) * 16777619) & 0xFFFFFFFF
    struct.pack_into("<32I", buf, len(buf) - 136, *lanes)
    Reader(bytes(buf))
    return bytes(buf)


def mutations(raw):
    r = Located(raw)
    a, b = 30, 35
    check((r.bodies[a].parent, r.bodies[b].parent) == (28, 33), "closure parents")
    parent = reseal(raw, {r.parents[a]: 33, r.parents[b]: 28})
    literal = max(r.pool.values(), key=len)
    start = raw.index(literal + b"\0", len(r.elf), r.end)
    changed = reseal(raw, {start: literal[0] ^ 1})
    check(Reader(changed).pool != r.pool, "missing literal mutation")
    pos = r.cleanups[0]
    cleanup = reseal(raw, {pos: int(raw[pos] == 0)})
    check(Reader(cleanup).bodies != r.bodies, "missing cleanup mutation")
    return {"parent": parent, "literal": changed, "cleanup": cleanup}
