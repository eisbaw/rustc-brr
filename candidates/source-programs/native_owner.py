"""Audit all GPU7 definitions, call tables and final linked code using GNU binutils."""

from array import array
import struct

from source_graph import control, graph, require, sha


def section(path, name):
    (row,) = [
        line.split()
        for line in control.output("objdump", "-h", path).splitlines()
        if line.split()[1:2] == [name]
    ]
    size, address, _, start = (int(x, 16) for x in row[2:6])
    data = path.read_bytes()[start : start + size]
    require(len(data) == size, name)
    return address, data


def code(path, names, expected=None, anchor="main"):
    base, data = section(path, ".text")
    result = {}
    records = [
        line.split() for line in control.output("nm", "-S", "--defined-only", path).splitlines()
    ]
    if expected:
        # The linker can retain a private std copy of a monomorphization.
        # All definitions in this module occupy one contiguous text section.
        addresses = [int(f[0], 16) for f in records if f[-1] == anchor]
        require(len(addresses) == 1, f"missing or duplicate anchor {anchor}")
        offset = addresses[0] - base - expected[anchor][0]
    for fields in records:
        if fields[-1] in names:
            address, size, kind, name = fields
            start = int(address, 16) - base
            if expected and start != offset + expected[name][0]:
                continue
            end = start + int(size, 16)
            require(
                kind.lower() == "t" and 0 <= start < end <= len(data) and name not in result,
                f"invalid code extent {name}",
            )
            result[name] = (start, data[start:end])
    require(result.keys() == names, f"missing definitions {names - result.keys()}")
    return result


def relocations(obj):
    tables = {}
    for line in control.output("readelf", "-rW", obj).splitlines():
        if line.startswith("Relocation section "):
            entries = tables.setdefault(line.split("'")[1], {})
        elif "R_AARCH64_" in line:
            at, _, kind, _, name, sign, addend = line.split()
            require(sign == "+" and int(at, 16) not in entries, line)
            entries[int(at, 16)] = (kind, name, int(addend, 16))
    return tables


def unwind(obj, functions, reloc):
    """Check CIE, all FDE bindings and every call site against machine instructions."""
    frames = control.output("readelf", "-wf", obj)
    require('"zPLR"' in frames and frames.count(" FDE ") == len(functions), "bad CIE or FDE count")
    _, tables = section(obj, ".gcc_except_table")
    _, data = section(obj, ".eh_frame")
    entries = reloc[".rela.eh_frame"]
    require(
        len(entries) == 1 + 2 * len(functions)
        and entries[19] == ("R_AARCH64_PREL32", ".Lpersonality", 0)
        and ("R_AARCH64_ABS64", "rust_eh_personality", 0) in reloc[".rela.data.rel.ro"].values(),
        "personality relocation",
    )
    offset, cursor, seen, calls, pads = 28, 0, set(), 0, 0
    while offset < len(data):
        size, cie, _, length, aug = struct.unpack_from("<4IB", data, offset)
        kind, name, addend = entries[offset + 8]
        require(
            kind == "R_AARCH64_PREL32"
            and not addend
            and name not in seen
            and cie == offset + 4
            and aug == 4
            and length == len(functions[name][1])
            and entries[offset + 17] == ("R_AARCH64_PREL32", ".Llsda", cursor),
            name,
        )
        seen.add(name)
        offset += size + 4
        require(tables[cursor : cursor + 3] == b"\xff\xff\x03", "LSDA encoding")
        a, b, c = tables[cursor + 3 : cursor + 6]
        size = (a & 127) | ((b & 127) << 7) | (c << 14)
        require(a >= 128 and b >= 128 and c < 128 and size % 13 == 0, "LSDA length")
        cursor += 6
        start, body = functions[name]
        expected = [
            i * 4
            for i, (word,) in enumerate(struct.iter_unpack("<I", body))
            if word in (0x94000000, 0xD63F01C0)
            and not any(
                handler in reloc[".rela.text"].get(start + i * 4, ("", ""))[1]
                for handler in ("panic_in_cleanup", "panic_cannot_unwind")
            )
        ]
        actual = []
        for pc, span, target, action in struct.iter_unpack("<IIIB", tables[cursor : cursor + size]):
            require(span == 4 and not action and not target % 4 and target + 8 <= length, name)
            actual.append(pc)
            calls += 1
            pads += bool(target)
        require(actual == expected, f"call sites {name}: {actual} vs {expected}")
        cursor += size
    require(
        offset == len(data) and cursor == len(tables) and seen == functions.keys() and pads,
        "incomplete unwind table",
    )
    return dict(calls=calls, pads=pads, frames=len(seen), lsda=len(tables))


class Ownership:
    """Compare every nonrelocated instruction with the captured device reply."""

    def __init__(self, path, anchor="main"):
        self.anchor = anchor
        symbols = graph.text_symbols(path)
        self.names = set(symbols)
        require(len(self.names) == len(symbols) and anchor in self.names, symbols)
        self.functions = code(path, self.names)
        self.reloc = relocations(path)
        self.obj = graph.fingerprint(path.read_bytes())

    def linked(self, binary):
        linked = code(binary, self.names, self.functions, self.anchor)
        for name, (start, data) in self.functions.items():
            body = linked[name][1]
            require(len(body) == len(data), f"substituted function length {name}")
            for i in range(0, len(body), 4):
                if start + i not in self.reloc[".rela.text"]:
                    require(
                        body[i : i + 4] == data[i : i + 4], f"substituted instruction {name} + {i}"
                    )

    def audit(
        self, root, obj, binary, request, oracle, count, *, crate="tiny", args=("123",), probes=()
    ):
        program = self.anchor == "main"
        words = array("I", request)
        require(words[0] == 0x37555047 and words[1] * 4 == len(request), "GPU7")
        names = {
            i: request[words[i + 1] * 4 : words[i + 1] * 4 + words[i + 2] - 1].decode()
            for i in range(6, 6 + 12 * words[2], 12)
        }
        definitions = [s for i, s in names.items() if words[i] == 1]
        imports = [s for i, s in names.items() if words[i] == 3]
        require(
            sorted(definitions) == sorted(self.names) == sorted(oracle),
            f"independent LLVM definitions differ: {self.names ^ oracle}",
        )
        require(
            len(self.names) == count + (6 if program else 0), "missing entry or allocator adapters"
        )
        extern = [line.split()[-1] for line in control.output("nm", "-u", obj).splitlines()]
        require(
            sorted(extern) == sorted(imports)
            and "rust_eh_personality" in imports
            and "_Unwind_Resume" in imports
            and (not program or any("lang_start_internal" in s for s in imports)),
            f"imports {set(extern) ^ set(imports)}",
        )
        linked_names = {
            line.split()[-1].split("@")[0] for line in control.output("nm", binary).splitlines()
        }
        require(set(imports) <= linked_names, f"missing imports {set(imports) - linked_names}")
        self.linked(binary)
        if program:
            (rust_main,) = [s for s in self.names if s.endswith(f"{len(crate)}{crate}4main")]
            (start,) = [
                s
                for s in self.names
                if "10lang_start" in s and "closure" not in s and s.startswith("_RINv")
            ]
            probes = ("main", start, rust_main, *probes)
        probes = [
            graph.require_trap(binary, root / f"trap-{i}", symbol, args)
            for i, symbol in enumerate(probes)
        ]
        return dict(
            text=sorted(self.names),
            imports=imports,
            probes=probes,
            elf=sha(obj.read_bytes()),
            unwind=unwind(obj, self.functions, self.reloc),
        )
