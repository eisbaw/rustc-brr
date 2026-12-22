"""Decode the pinned ELF64 AArch64 branch and address sites with binutils."""
from collections import Counter
import os
import re
import struct
import subprocess

from stock import check


def sign(value, bits):
    return value - (1 << bits) if value >> (bits - 1) else value


def graph(path):
    report = subprocess.check_output(["readelf", "-hSsrW", path], text=True,
                                     env=dict(os.environ, LC_ALL="C"))
    check("AArch64" in report and "ELF64" in report and "little endian" in report, path)
    offset, size = re.findall(r"\[\s*1\] \.text +PROGBITS +\w+ +(\w+) +(\w+)", report)[0]
    offset, size = int(offset, 16), int(size, 16)
    text = path.read_bytes()[offset:offset+size]
    check(len(text) == size, path)
    starts, sizes, imports, reloc = {}, {}, set(), {}
    for line in report.splitlines():
        fields = line.split()
        if "FUNC" in fields:
            _, addr, n, _, bind, vis, section, name = fields
            check(bind == "GLOBAL" and vis == "DEFAULT", line)
            if section == "UND":
                check(name not in imports, name)
                imports.add(name)
            else:
                start, length = int(addr, 16), int(n)
                check(section == "1" and name not in sizes and start not in starts
                      and length and not length % 4, line)
                starts[start], sizes[name] = name, length
        if "R_AARCH64_CALL26" in fields:
            pc = int(fields[0], 16)
            check(pc not in reloc and fields[5:] == ["+", "0"], line)
            reloc[pc] = fields[4]
    check(set(reloc.values()) == imports, "unresolved external call")
    edges, indirect = [], []
    cursor = 0
    for start, name in sorted(starts.items()):
        check(cursor == start, ("text gap", name))
        cursor += sizes[name]
        # Walk executable successors. Derive formatters embed strings behind
        # unconditional branches. Scanning every word would count data as code.
        todo, seen = [start], set()
        while todo:
            pc = todo.pop()
            check(start <= pc < cursor and not pc % 4, ("bad successor", name, pc))
            if pc in seen:
                continue
            seen.add(pc)
            w, = struct.unpack_from("<I", text, pc)
            if pc in reloc:
                check(w == 0x94000000, ("BL placeholder", name, pc))
                edges.append((name, "external", reloc.pop(pc), pc))
                todo.append(pc + 4)
                continue
            if w == 0xd65f03c0 or w & 0xffe0001f == 0xd4200000:
                continue
            if w & 0xfc000000 != 0x14000000 and w & 0xfffffc1f != 0xd61f0000:
                todo.append(pc + 4)
            if w & 0xff000010 == 0x54000000 or w & 0x7e000000 == 0x34000000:
                todo.append(pc + 4 * sign((w >> 5) & 0x7ffff, 19))
            if w & 0x7e000000 == 0x36000000:
                todo.append(pc + 4 * sign((w >> 5) & 0x3fff, 14))
            if (w & 0x7c000000) == 0x14000000:
                target = pc + 4 * sign(w & 0x03ffffff, 26)
                kind = "BL" if w >> 31 else "B"
            elif (w & 0x9f000000) == 0x10000000:
                if name.startswith("gpu_derive_") and w == 0x10000042:
                    continue  # address of debug name bytes
                target = pc + sign(((w >> 3) & 0x1ffffc) | ((w >> 29) & 3), 21)
                kind = "ADR"
            elif (w & 0xfffffc1f) in (0xd61f0000, 0xd63f0000):
                indirect.append((name, "BLR" if w & 0x200000 else "BR", (w >> 5) & 31, pc))
                continue
            else:
                continue
            if not start <= target < cursor:
                check(target in starts, ("inter-function target", name, pc, target))
                edges.append((name, kind, starts[target], pc))
            else:
                todo.append(target)
    check(cursor == len(text) and not reloc, path)
    return text, sizes, edges, indirect


def reach(edges, roots):
    todo, seen = list(roots), set()
    while todo:
        node = todo.pop()
        if node not in seen:
            seen.add(node)
            todo.extend(b for a, kind, b, _ in edges if a == node and kind != "external")
    return seen


def projected(refs, lir, q, methods):
    """Expand local dependencies carried in stock substitutions and trait receivers."""
    expected, deferred = [], []
    for owner, ref in refs.items():
        for site, call in ref["calls"].items():
            crate, target = call["target"]
            if not crate:
                check(target in refs, (owner, site, target))
                expected.append((owner, target, "direct", site))
            # Nested FnDef or Closure arguments select a local implementation
            # even if the outer callee is core::Result::map or Option::ok_or_else.
            args = call["signature"].partition("Binder { value: ")[2]
            for what, key in re.findall(r"(FnDef|Closure)\(DefId\(0:(\d+) ~ ", args):
                key = int(key)
                check(key in refs, (owner, key))
                if call["path"].endswith("::from_fn"):
                    deferred.append((owner, key, site))
                else:
                    expected.append((owner, key, what, site))
            method = call["path"].split("::")[-1]
            if method in ("eq", "cmp") and crate:
                for (adt, name), callee in methods.items():
                    if name == method and re.search(r"\b" + adt + r"\b", args):
                        expected.append((owner, callee, "trait", site))
    # Nested Debug dispatch is erased to &dyn Debug in stock signatures.
    # Join field bindings to the exact reference type of each fmt receiver.
    debug = {}
    for op in lir.ops:
        if op.op == 26 and refs[op.body]["path"].endswith("::fmt") and q.text(q.nodes[op.site][8]) == "self":
            check(op.ty not in debug, ("duplicate formatter", op.ty))
            debug[op.ty] = op.body
    for op in lir.ops:
        if (op.op == 26 and op.body in debug.values() and op.ty in debug
                and q.text(q.nodes[op.site][8]).startswith("__self_")):
            expected.append((op.body, debug[op.ty], "debug_field", op.site))
    return expected, deferred


def compare(folder, names, expected, generic, hooks, wrappers):
    text, sizes, edges, dynamic = graph(folder/"gpu.o")
    private = {name: key for key, name in names.items()}
    roots = {f"gpu_rust_{key}": key for key in wrappers}
    check(set(sizes) == private.keys() | roots.keys(), ("unknown symbol", folder))
    observed = Counter((private[a], private[b]) for a, kind, b, _ in edges if a in private and b in private)
    wanted = Counter((a, b) for a, b, _, _ in expected)
    check(wanted == observed, ("local dependencies", wanted-observed, observed-wanted))
    check(all(kind == ("ADR" if private[b] in (30, 35) else "BL")
              or (kind == "B" and private[a] in (233, 271, 294))
              for a, kind, b, _ in edges if a in private and b in private), "local transfer kind")
    # FnMut dispatch and debug events are data-dependent. Validate every
    # static indirect site and leave its runtime destination unresolved.
    counts = Counter((a, kind, reg) for a, kind, reg, _ in dynamic)
    wanted = Counter((names[key], "BLR", 10) for key in hooks)
    wanted.update((f"gpu_rust_{key}", "BR", 9) for key in generic if wrappers)
    debug = {a: n for (a, kind, reg), n in counts.items() if (kind, reg) == ("BLR", 21)}
    check(set(debug) == {names[k] for k in names if k in (129, 144, 226, 264, 288)}, debug)
    wanted.update({(a, "BLR", 21): n for a, n in debug.items()})
    check(counts == wanted, ("indirect sites", counts-wanted, wanted-counts))
    if roots:
        check((folder/"gpu.bin").read_bytes() == text, folder)
        calls = Counter((roots[a], private[b]) for a, kind, b, _ in edges if a in roots and b in private)
        check(calls == Counter((i, i) for i in wrappers if i in names), ("ABI calls", calls))
        check(reach(edges, roots) == set(sizes), ("unreachable", set(sizes)-reach(edges, roots)))
    return dict(edges=edges, indirect=dynamic, sizes=sizes, symbols=len(sizes),
                roots=sorted(roots), private_reachable=len(reach(edges, roots)-roots.keys()))
