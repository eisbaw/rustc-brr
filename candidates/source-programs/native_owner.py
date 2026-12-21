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


def linked_targets(binary, links, base, constants, constant_offsets, relocated):
    """Resolve GPU symbols using the executable's symbols, PLT and constant bytes."""
    targets = {}
    for line in control.output("nm", "--defined-only", binary).splitlines():
        fields = line.split()
        if len(fields) == 3:
            address, _, symbol = fields
            targets.setdefault(symbol, set()).add(int(address, 16))
    for line in control.output("objdump", "-d", "-j", ".plt", binary).splitlines():
        if line.endswith("@plt>:"):
            address, label = line.split()
            targets[label[1:-6]] = {int(address, 16)}
    for symbol, (start, _) in links.items():
        targets[symbol] = {base + start}

    # The linker discards .Lconst names. Locate the object's contiguous
    # .data.rel.ro using *only* its bytes outside ABS64 relocation slots.
    if constant_offsets:
        address, data = section(binary, ".data.rel.ro")
        runs, start = [], 0
        for offset in sorted(relocated) + [len(constants)]:
            if offset > start:
                runs.append((start, constants[start:offset]))
            start = offset + 8
        require(runs, "no unrelocated constant witness")
        pos, anchor = max(runs, key=lambda pair: len(pair[1]))
        matches = []
        cursor = data.find(anchor)
        while cursor != -1:
            origin = cursor - pos
            if (0 <= origin <= len(data) - len(constants) and
                    all(data[origin+i:origin+i+len(raw)] == raw for i, raw in runs)):
                matches.append(address + origin)
            cursor = data.find(anchor, cursor + 1)
        require(len(matches) == 1, f"ambiguous linked constants {matches}")
        for symbol, offset in constant_offsets.items():
            targets[symbol] = {matches[0] + offset}
    return targets


def verify_relocations(binary, original, linked, targets, relocs, base):
    """Check all GPU7 .text patches, including relaxed ADR pairs and local-exec TLS."""
    checked = set()
    for at, (kind, name, addend) in sorted(relocs.items()):
        if at in checked:
            continue
        require(name in targets and len(targets[name]) == 1, f"ambiguous target {name}")
        target = next(iter(targets[name])) + addend
        pc = base + at
        if kind == "R_AARCH64_CALL26":
            word, = struct.unpack_from("<I", linked, at)
            signed = ((word & 0x3ffffff) ^ 0x2000000) - 0x2000000
            require(word >> 26 == 0x25 and pc + 4 * signed == target,
                    f"substituted call target {name} + {at}")
            checked.add(at)
            continue
        pair = struct.unpack_from("<II", linked, at)
        hi, lo = struct.unpack_from("<II", original, at)
        if kind == "R_AARCH64_TLSLE_ADD_TPREL_HI12":
            # The frozen GNU/Linux executable uses an 8- or 16-aligned
            # static TLS block directly after AArch64's two-word TCB.
            header, = [l.split() for l in control.output("readelf", "-lW", binary).splitlines()
                       if l.strip().startswith("TLS ")]
            require(int(header[-1], 0) <= 16, "unsupported TLS alignment")
            offset = target + 16
            expected = (hi | (offset >> 12) << 10, lo | (offset & 4095) << 10)
            valid = pair == expected
            low_kind = "R_AARCH64_TLSLE_ADD_TPREL_LO12_NC"
        else:
            require(kind == "R_AARCH64_ADR_PREL_PG_HI21", f"unhandled relocation {kind}")
            low_kind = "R_AARCH64_ADD_ABS_LO12_NC"
            def adr(opcode, delta):
                return opcode | ((delta & 3) << 29) | (((delta >> 2) & 0x7ffff) << 5)
            page = adr(hi, (target >> 12) - (pc >> 12))
            valid = pair == (page, lo | (target & 4095) << 10)
            # Linkers can relax ADRP/ADD to NOP/ADR or ADR/NOP.
            for index in (0, 1):
                delta = target - (pc + 4*index)
                if -(1 << 20) <= delta < (1 << 20):
                    valid |= (pair[index] == adr(0x10000000 | (lo & 31), delta)
                              and pair[1-index] == 0xd503201f)
        require(valid and relocs.get(at + 4) == (low_kind, name, addend),
                f"substituted relocation {kind} {name} + {at}")
        checked.update((at, at + 4))
    require(checked == relocs.keys(), "missing relocation witness")


class Ownership:
    """Compare code bytes and all linked relocation targets with the device reply."""

    def __init__(self, path, anchor="main"):
        self.anchor = anchor
        symbols = graph.text_symbols(path)
        self.names = set(symbols)
        require(len(self.names) == len(symbols) and anchor in self.names, symbols)
        self.functions = code(path, self.names)
        self.reloc = relocations(path)
        _, self.original = section(path, ".text")
        _, self.constants = section(path, ".data.rel.ro")
        self.constant_offsets = {
            fields[7]: int(fields[1], 16)
            for line in control.output("readelf", "-sW", path).splitlines()
            if len(fields := line.split()) == 8 and fields[3] == "OBJECT" and
            fields[7].startswith(".Lconst.")
        }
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
        base, text = section(binary, ".text")
        start = linked[self.anchor][0] - self.functions[self.anchor][0]
        targets = linked_targets(binary, linked, base, self.constants, self.constant_offsets,
                                 self.reloc.get(".rela.data.rel.ro", {}))
        verify_relocations(binary, self.original, text[start:start+len(self.original)], targets,
                           self.reloc[".rela.text"], base + start)

    def retarget_call(self, binary, output):
        """Flip only imm26 bit zero of one linked BL. Never execute the damaged binary."""
        linked = code(binary, self.names, self.functions, self.anchor)
        start = linked[self.anchor][0] - self.functions[self.anchor][0]
        at = next(i for i, value in self.reloc[".rela.text"].items() if value[0] == "R_AARCH64_CALL26")
        _, text = section(binary, ".text")
        blob = bytearray(binary.read_bytes())
        require(blob.count(text) == 1, "ambiguous text")
        blob[blob.index(text) + start + at] ^= 1
        output.write_bytes(blob)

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
