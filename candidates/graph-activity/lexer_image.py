"""Reconcile the resident lexer output, Cargo rlib and linked AArch64 instructions."""

from hashlib import sha256
import json
import re
import struct
import subprocess


def check(ok, why):
    if not ok:
        raise ValueError(why)


def digest(data):
    return sha256(data).hexdigest()


def member(deps, crate):
    (path,) = deps.glob(f"lib{crate}-*.rlib")
    names = subprocess.check_output(["ar", "t", path], text=True).splitlines()
    check(
        names[:2] == ["lib.rmeta", "lib.rmeta-link"]
        and len(names) == 3
        and names[2].endswith(".resident_gpu.rcgu.o"),
        names,
    )
    return path, subprocess.check_output(["ar", "p", path, names[2]])


def cstr(table, index):
    return table[index : table.index(b"\x00", index)].decode()


class Image:
    def __init__(self, data, kind):
        self.data = data
        check(
            data[:6] == b"\x7fELF\x02\x01"
            and struct.unpack_from("<HH", data, 16) == (kind, 183),
            "wrong ELF",
        )
        start = struct.unpack_from("<Q", data, 40)[0]
        stride, count, idx = struct.unpack_from("<HHH", data, 58)
        check(
            stride == 64 and start + count * stride <= len(data), "ELF section bounds"
        )
        headers = [
            struct.unpack_from("<IIQQQQIIQQ", data, start + i * stride)
            for i in range(count)
        ]

        def body(h):
            check(h[4] + h[5] <= len(data), "truncated section")
            return data[h[4] : h[4] + h[5]]

        names = body(headers[idx])
        self.sections = {cstr(names, h[0]): body(h) for h in headers}
        check(len(self.sections) == count, "ambiguous section")

    def symbols(self, dynamic=False):
        strings = self.sections[".dynstr" if dynamic else ".strtab"]
        table = self.sections[".dynsym" if dynamic else ".symtab"]
        return [
            (cstr(strings, k), sec, at, n)
            for k, _, _, sec, at, n in struct.iter_unpack("<IBBHQQ", table)
        ]

    def code_limit(self):
        ph = struct.unpack_from("<Q", self.data, 32)[0]
        stride, count = struct.unpack_from("<HH", self.data, 54)
        (load,) = [
            x
            for i in range(count)
            if (x := struct.unpack_from("<II6Q", self.data, ph + i * stride))[0] == 1
            and x[1] & 1
        ]
        check(
            load[2] == load[3] == 0 and 0 < load[5] <= len(self.data),
            "unexpected executable segment",
        )
        return load[5]


def inspect(lexer, unicode, program):
    obj = Image(lexer, 1)
    xid = Image(unicode, 1)
    pie = Image(program, 3)
    limit = pie.code_limit()
    code = obj.sections[".text"]
    symbols = obj.symbols()
    dyn = pie.symbols(True)
    slots = {
        at: dyn[info >> 32][0]
        for at, info, addend in struct.iter_unpack("<QQq", pie.sections[".rela.dyn"])
        if info & 0xFFFFFFFF == 1025 and not addend
    }
    calls = {}
    for off, info, addend in struct.iter_unpack("<QQq", obj.sections[".rela.text"]):
        name, sec, _, _ = symbols[info >> 32]
        check(
            not sec
            and not addend
            and info & 0xFFFFFFFF == 283
            and off % 4 == 0
            and 0 <= off <= len(code) - 4
            and off not in calls,
            off,
        )
        calls[off] = name
    first = min(calls)
    check(
        first >= 64 and program[:limit].count(code[:first]) == 1,
        "missing or duplicate lexer code",
    )
    base = program.index(code[:first])
    check(base % 4 == 0 and base + len(code) <= limit, "outside executable segment")
    direct = {
        name: (at, n)
        for name, sec, at, n in xid.symbols()
        if sec == 1 and n and name in calls.values()
    }
    patches = {
        at: (info, addend)
        for at, info, addend in struct.iter_unpack("<QQq", xid.sections[".rela.text"])
    }
    xid_base = None
    linked = bytearray(program[base : base + len(code)])
    for off, name in calls.items():
        word = struct.unpack_from("<I", linked, off)[0]
        check(
            word >> 26 == 0x25 and struct.unpack_from("<I", code, off)[0] >> 26 == 0x25,
            off,
        )
        pc = base + off + 4 * ((word & 0x1FFFFFF) - (word & 0x2000000))
        check(0 <= pc <= limit - 8 and not base <= pc < base + len(code), pc)
        if name in direct:
            pos, n = direct[name]
            if xid_base is None:
                xid_base = pc - pos
            check(pc == xid_base + pos and 0 < n <= limit - pc, name)
            original = xid.sections[".text"]
            check(pos + n <= len(original) and n % 4 == 0, name)
            for i in range(0, n, 4):
                expected = struct.unpack_from("<I", original, pos + i)[0]
                if pos + i in patches:
                    # Both exported Unicode methods call local helpers.
                    info, addend = patches[pos + i]
                    _, section, destination, length = xid.symbols()[info >> 32]
                    delta = destination - pos - i
                    check(
                        info & 0xFFFFFFFF == 283
                        and not addend
                        and section == 1
                        and destination + length <= len(original)
                        and expected >> 26 == 0x25
                        and delta % 4 == 0,
                        name,
                    )
                    expected = 0x94000000 | ((delta // 4) & 0x3FFFFFF)
                check(struct.unpack_from("<I", program, pc + i)[0] == expected, name)
        else:
            load, br = struct.unpack_from("<II", program, pc)
            check(load & 0xFF00001F == 0x58000010 and br == 0xD61F0200, name)
            got = pc + 4 * (((load >> 5) & 0x3FFFF) - ((load >> 5) & 0x40000))
            check(slots[got] == name, (name, got))
        linked[off : off + 4] = code[off : off + 4]
    check(
        linked == code and len(direct) == 2 and len(calls) > len(direct),
        "changed emitted instruction",
    )
    return dict(
        words=len(code) // 4,
        calls=len(calls),
        unicode_symbols=sorted(direct),
        base=base,
    )


def verify_product(root, target):
    tag = target["tag"]
    folder = root / "attempts" / tag
    out = root / "targets" / tag / "release"
    rec = json.loads((folder / "rustc_lexer.json").read_bytes())
    packet = (folder / "native.o").read_bytes()
    answer = json.loads((folder / "worker.out").read_bytes())
    check(
        answer == rec["worker"]
        and not answer["error"]
        and answer["cohort"]["nonce"]
        == rec["library_nonce"]
        == int(target["physical"]["rustc_lexer"]["nonce"]),
        tag,
    )
    path, lexer = member(out / "deps", "rustc_lexer")
    _, unicode = member(out / "deps", "unicode_xid")
    exe = (out / "compiler").read_bytes()
    check(
        digest(packet) == rec["object"]
        and digest(lexer) == rec["elf"]
        and digest(path.read_bytes()) == rec["archive"]
        and digest(exe) == target["binary"],
        tag,
    )
    check(
        len(packet) == answer["output_bytes"]
        and packet.startswith(lexer)
        and packet[-4:] == b"LRM1"
        and int.from_bytes(packet[-8:-4], "little") == len(lexer) == rec["elf_bytes"],
        tag,
    )
    checksum = 0xCBF29CE484222325
    for byte in lexer:
        checksum = ((checksum ^ byte) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    (retained,) = [item for item in target["retained"] if item["role"] == "0"]
    (request,) = re.findall(
        r"^GPU PIE member crate=rustc_lexer checksum=(\w+) ",
        (folder / "program.err").read_text(),
        re.M,
    )
    check(
        int(retained["graph"]) == target["graph_id"]
        and int(retained["bytes"]) == len(lexer)
        and retained["checksum"] == request == rec["product"] == f"{checksum:016x}",
        tag,
    )
    result = inspect(lexer, unicode, exe)
    check(result["words"] == answer["words"], tag)
    return result
