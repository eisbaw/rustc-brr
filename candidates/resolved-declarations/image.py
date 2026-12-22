"""Decode trusted disposable QIN2, QIN3 and QIN4 files."""
import struct


class Image:
    def __init__(self, path):
        data = path.read_bytes()
        self.magic, *h = struct.unpack_from("<4s10I", data)
        if self.magic not in (b"QIN2", b"QIN3", b"QIN4"):
            raise ValueError(f"{path}: unexpected {self.magic!r}")
        pos = 44

        def read(n, width):
            nonlocal pos
            end = pos + n * width * 4
            if end > len(data):
                raise ValueError(f"{path}: truncated table at {pos}")
            rows = list(struct.iter_unpack(f"<{width}I", data[pos:end]))
            pos = end
            return rows

        self.crates = read(h[0], 5)
        self.owners = read(h[1], 5)
        self.nodes = read(h[2], 16)
        self.bodies = read(h[3], 7)
        self.args = read(h[4], 3)
        self.traits = read(h[5], 3)
        self.files = read(h[7], 4)
        self.operands = read(h[2], 5)
        self.edges = [i for i, in read(h[8], 1)]
        self.imports = read(h[9], 7)
        self.typed = read(h[2], 12) if self.magic == b"QIN3" else []
        self.pool = data[pos:pos + h[6]]
        pos += h[6]
        if self.magic == b"QIN4":
            pos = (pos + 3) & ~3
            count, = read(1, 1)[0]
            self.decls = read(h[2], 4)
            self.candidates = read(count, 9)
        if pos != len(data):
            raise ValueError(f"{path}: length {len(data)} expected {pos}")

    def text(self, offset):
        return self.pool[offset:self.pool.index(0, offset)].decode()

    def children(self, index):
        start, length, *_ = self.operands[index]
        return self.edges[start:start + length]
