"""Read local QIN controls and validate the numeric QIN5 type and capture tables."""
import struct


class Image:
    def __init__(self, path):
        data = path.read_bytes()
        self.magic, *h = struct.unpack_from("<4s10I", data)
        if self.magic not in (b"QIN2", b"QIN3", b"QIN4", b"QIN5"):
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
        self.typed = read(h[2], 12) if self.magic in (b"QIN3", b"QIN5") else []
        self.pool = data[pos:pos + h[6]]
        pos += h[6]
        if self.magic in (b"QIN4", b"QIN5"):
            pos = (pos + 3) & ~3
            count, = read(1, 1)[0]
            self.decls = read(h[2], 4)
            self.candidates = read(count, 9)
        if self.magic == b"QIN5":
            def table(width):
                count, = read(1, 1)[0]
                return read(count, width)

            self.types = table(6)
            self.parameters = table(3)
            self.sites = table(4)
            self.adjustments = table(6)
            self.bindings = table(5)
            self.patterns = table(3)
            self.captures = table(12)
            self.projections = table(4)
            self.fields = table(2)
            self.validate()
        if pos != len(data):
            raise ValueError(f"{path}: length {len(data)} expected {pos}")

    def text(self, offset):
        return self.pool[offset:self.pool.index(0, offset)].decode()

    def children(self, index):
        start, length, *_ = self.operands[index]
        return self.edges[start:start + length]

    def type_row(self, type_id):
        if not 1 <= type_id <= len(self.types):
            raise ValueError(f"QIN5 invalid type ID {type_id}")
        return self.types[type_id - 1]

    def type_args(self, type_id):
        *_, start, count = self.type_row(type_id)
        return self.parameters[start:start + count]

    def validate(self):
        """Check structure independently of the QIN3 diagnostic spelling of a type."""
        if len(self.sites) != len(self.nodes):
            raise ValueError("QIN5 incomplete site table")

        def arguments(start, count, limit):
            if start + count > len(self.parameters):
                raise ValueError(f"QIN5 invalid argument range {start}+{count}")
            for kind, value, aux in self.parameters[start:start + count]:
                if kind not in range(1, 6) or (kind == 1 and not 0 < value < limit):
                    raise ValueError(f"QIN5 invalid or recursive argument {(kind, value, aux)}")

        crates = {row[0] for row in self.crates}
        for i, (tag, _, crate, _, start, count) in enumerate(self.types, 1):
            if tag not in range(1, 18) or crate not in crates:
                raise ValueError(f"QIN5 invalid type {i}")
            arguments(start, count, i)

        targets = {}
        for site, kind, _, target, crate, _ in self.adjustments:
            if site >= len(self.nodes) or kind not in range(1, 10) or crate not in crates:
                raise ValueError(f"QIN5 invalid adjustment at {site}")
            self.type_row(target)
            targets[site] = target
        names = {}
        scalars = {(1, 0): 1, (2, 0): 2, (4, 3): 3, (4, 4): 4}
        for i, ((before, after, start, count), typed) in enumerate(zip(self.sites, self.typed)):
            if bool(before) != bool(typed[0]) or bool(count) != bool(typed[7]):
                raise ValueError(f"QIN5 inconsistent type or substitutions at {i}")
            if after != targets.get(i, before) or bool(typed[3]) != (i in targets):
                raise ValueError(f"QIN5 mismatched adjustment at {i}")
            arguments(start, count, len(self.types) + 1)
            if not before:
                continue
            for identity, spelling in zip((before, after), typed[:2]):
                if names.setdefault(identity, spelling) != spelling:
                    raise ValueError(f"QIN5 type {identity} has conflicting spellings at {i}")
            base = self.type_row(before)
            scalar = scalars.get(base[:2], 0)
            reference = 0
            if base[0] == 9:
                reference = base[1] + 1
                args = self.type_args(before)
                if len(args) != 2 or args[0][0] == 1 or args[1][0] != 1:
                    raise ValueError(f"QIN5 malformed reference at {i}")
                base = self.type_row(args[1][1])
            record = base[3] if base[0] == 11 and base[2] == 0 else 0
            if (scalar, record, reference) != (typed[2], typed[10], typed[11]):
                raise ValueError(f"QIN5 type graph disagrees with QIN3 scalar, ADT or ref at {i}")

        bindings = set()
        for site, canonical, mode, mutable, type_id in self.bindings:
            if (site >= len(self.nodes) or canonical >= len(self.nodes) or site in bindings
                    or self.nodes[site][9] != canonical or mode > 4 or mutable > 1
                    or self.sites[site][0] != type_id):
                raise ValueError(f"QIN5 invalid binding at {site}")
            bindings.add(site)
        if bindings != {i for i, n in enumerate(self.nodes)
                        if self.text(n[6]) == "Pat" and self.text(n[7]) == "Binding"}:
            raise ValueError("QIN5 incomplete binding inventory")
        for site, kind, source in self.patterns:
            if site >= len(self.nodes) or kind not in (1, 2, 3):
                raise ValueError(f"QIN5 invalid pattern adjustment at {site}")
            self.type_row(source)
        fields = dict(self.fields)
        if len(fields) != len(self.fields) or any(site >= len(self.nodes) for site in fields):
            raise ValueError("QIN5 invalid field inventory")
        for i, typed in enumerate(self.typed):
            if typed[8]:
                parent = self.nodes[i][2]
                field_site = parent if self.text(self.nodes[parent][6]) == "ExprField" else i
                if fields.get(field_site) != typed[8] - 1:
                    raise ValueError(f"QIN5 field mismatch at {i}")
        self._validate_captures(bindings)

    def _validate_captures(self, bindings):
        # The last closure argument is rustc's tuple of stored upvar types.
        # Using the tuple also detects an entirely omitted closure capture list.
        expected = {}
        for i, node in enumerate(self.nodes):
            if self.text(node[7]) != "Closure":
                continue
            closure = self.sites[i][0]
            if self.type_row(closure)[0:4] != (13, 0, 0, node[9]):
                raise ValueError(f"QIN5 mismatched closure at {i}")
            args = self.type_args(closure)
            if not args or args[-1][0] != 1 or self.type_row(args[-1][1])[0] != 8:
                raise ValueError(f"QIN5 missing upvar tuple at {i}")
            for slot, upvar in enumerate(self.type_args(args[-1][1])):
                expected[node[9], slot] = upvar

        offset = 0
        for closure, slot, base, use, root, place, stored, start, count, mutable, path, cause in self.captures:
            if (expected.pop((closure, slot), None) != (1, stored, 0)
                    or base not in bindings or self.sites[base][0] != root
                    or mutable > 1 or use not in range(1, 6)
                    or start != offset or start + count > len(self.projections)
                    or any(x >= len(self.nodes) and x != 0xffffffff for x in (path, cause))):
                raise ValueError(f"QIN5 mismatched capture {closure}/{slot}")
            actual = root
            for kind, _, _, actual in self.projections[start:start + count]:
                if kind not in range(1, 7):
                    raise ValueError(f"QIN5 invalid projection on {closure}/{slot}")
                self.type_row(actual)
            if actual != place:
                raise ValueError(f"QIN5 mismatched capture place {closure}/{slot}")
            if use <= 3:
                if (self.type_row(stored)[:2] != (9, int(use != 1))
                        or self.type_args(stored)[1:] != [(1, place, 0)]):
                    raise ValueError(f"QIN5 mismatched capture borrow {closure}/{slot}")
            elif stored != place:
                raise ValueError(f"QIN5 mismatched value capture {closure}/{slot}")
            offset += count
        if expected or offset != len(self.projections):
            raise ValueError("QIN5 incomplete capture inventory")
