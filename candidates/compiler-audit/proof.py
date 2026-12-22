"""Offline TASK-124 evidence audit. Never execute archived binaries or record scripts."""

from collections import Counter
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "compiler-program"))
import manifest

elf = manifest.native
digest = manifest.digest
NEGATIVE = {
    "wrong-pin": "GPU source ABI requires 520023de9",
    "relative": "GPU source ABI requires 520023de9",
    "no-pin": "E0514",
    "isolation": "E0514",
    "missing": "whole backend failed",
    "stale": "wrong whole crate response",
}


def check(condition, *why):
    if not condition:
        raise ValueError(why)


def read(path):
    return json.loads(path.read_bytes())


def reject(controls, label, expected, probe):
    try:
        probe()
    except (ValueError, RuntimeError) as err:
        if expected not in str(err):
            raise
        controls[label] = expected
        return
    raise ValueError(("mutation escaped detection", label))


def fingerprint(raw):
    value = 0xCBF29CE484222325
    for b in raw:
        value = (value ^ b) * 0x100000001B3 & ((1 << 64) - 1)
    return value


def reply(folder):
    request = (folder / "request").read_bytes()
    data = (folder / "reply").read_bytes()
    obj = data[:-16]
    a, b = fingerprint(request), fingerprint(obj)
    check(data[-16:] == struct.pack("<QQ", a, b), "crossed request or object", folder)
    log = (folder / "err").read_text()
    receipts = re.findall(
        r"^GPU receipt crate=compiler request=(\w+) object=(\w+) pid=\d+$", log, re.M
    )
    check(
        receipts == [(f"{a:016x}", f"{b:016x}")]
        and (folder / "metrics").read_text() in log
        and "GPU ssa mask=31 " in log,
        "worker receipt",
        folder,
    )
    return obj, receipts[0]


def inventory(lines, reference, recorded):
    """Expand LLVM's own list before comparing the fork's ordered symbol records."""
    llvm = Counter()
    for line in reference:
        check(line.startswith("MONO_ITEM fn "), "unexpected LLVM inventory", line)
        key, units = line[10:].rsplit(" @@ ", 1)
        for placement in units.split():
            group, linkage = placement[:-1].split("[")
            llvm[group, linkage, key] += 1
    check(
        sorted(x for x in lines if x.startswith("MONO_ITEM ")) == sorted(reference),
        "LLVM inventory drift",
    )
    actual, units = Counter(), set()
    for line in lines:
        if line.startswith("GPU7_CGU\t"):
            group = line.split("\t")[1]
            check(group not in units, "duplicate CGU")
            units.add(group)
        elif line.startswith("GPU7_MONO\t"):
            _, group, linkage, symbol, key = line.split("\t")
            actual[group, linkage, key] += 1
            item = recorded["mono"].get(symbol)
            check(
                item
                and item["key"] == key
                and item["linkage"] == linkage
                and group in item["cgus"],
                "symbol substitution",
                symbol,
            )
    check(
        llvm == actual
        and set(llvm.values()) == {1}
        and {g for g, _, _ in llvm} == units
        and len(llvm) == recorded["placements"],
        "placement accounting",
    )
    return len(llvm)


def executable(folder):
    (binary,) = [f for f in folder.glob("compiler-*") if not f.suffix]
    return binary


def invocation(root, report, name, case, tag, deps):
    folder = root / "proof" / name / case
    row = report["proof"][name + "-" + case]
    cfg = report["config"]
    reference = report["traces"]["typed" if name == "stock" else name]["row"]["tag"]
    orig = read(root / "attempts" / reference / "compiler.dispatch")
    remote = Path(orig["cwd"]).parent
    dest = remote / "proof" / name / case
    cmd = [
        s.replace("/targets/" + reference + "/", "/targets/" + tag + "/")
        for s in orig["command"]
    ]
    check(
        cmd[0] == cfg["stock"]
        and cmd.count("codegen-units=16") == 1
        and cmd.count("opt-level=3") == 1,
        "Cargo profile",
        folder,
    )
    cmd[0] = cfg["stock"] if case == "cleanup-stock" else cfg["fork"]
    cmd[cmd.index("--out-dir") + 1] = str(dest)
    if case.startswith("cleanup"):
        cmd[cmd.index("compiler/src/main.rs")] = str(dest / "cleanup.rs")
    else:
        cmd += ["-Zprint-mono-items=yes", "-Zverbose-internals=yes", "-Cstrip=none"]
    sysroot = cfg["sysroot"]
    if case == "relative":
        sysroot = os.path.relpath(sysroot, orig["cwd"])
    cmd += ["--sysroot", sysroot]
    env = {}
    if case not in ("isolation", "cleanup-stock"):
        backend = (
            str(dest / "record")
            if case in ("native", "cleanup", "stale", "missing")
            else "llvm"
        )
        env = dict(
            RUSTC_GPU_PROGRAM="compiler", RUSTC_GPU_BACKEND=backend, GPU_SSA_MASK="31"
        )
        if case != "no-pin":
            env["RUSTC_GPU_SOURCE_ABI"] = "wrong" if case == "wrong-pin" else cfg["pin"]
    check(
        read(folder / "command.json")
        == {k: row[k] for k in ("command", "env", "exit", "deps")}
        and row["command"] == cmd
        and row["env"] == env,
        "command or pin",
        folder,
    )
    archives = [
        Path(s.split("=", 1)[1])
        for s in cmd
        if s.startswith(("bench_input=", "rustc_lexer="))
    ]
    check(
        len(archives) == 2
        and all(
            path.parent == remote / "targets" / tag / "release/deps"
            for path in archives
        )
        and {a.name: digest(deps / a.name) for a in archives} == row["deps"],
        "link inputs",
        folder,
    )
    err = (folder / "err").read_text()
    check("internal compiler error" not in err, "compiler crash", folder)
    if case in NEGATIVE:
        code = NEGATIVE[case]
        check(
            row["exit"] == 1
            and row["error"] == code
            and code in err
            and "GPU receipt" not in err
            and not any(not f.suffix for f in folder.glob("compiler-*")),
            "unisolated failure",
            folder,
        )
        if case in ("stale", "missing"):
            expected = (
                (root / "proof/stock/native/reply").read_bytes()
                if case == "stale"
                else b""
            )
            check(
                (folder / "reply").read_bytes() == expected
                and (folder / "request").read_bytes()
                == (folder.parent / "native/request").read_bytes(),
                "negative payload",
                folder,
            )
        return
    check(
        not row["exit"] and ("GPU receipt" in err) == (case in ("native", "cleanup")),
        "unexpected backend",
        folder,
    )
    panic = (folder / "panic.err").read_text()
    check(
        row["panic"] == dict(exit=101, diagnostic=panic) and "panicked at" in panic,
        "panic",
        folder,
    )
    if case.startswith("cleanup"):
        check(
            panic.count("cleanup-marker") == 1
            and panic.index("forced-after-input") < panic.index("cleanup-marker"),
            "cleanup diagnostic",
            folder,
        )
    else:
        check(
            "unwrap()" in panic
            and "None" in panic
            and digest(executable(folder)) == row["binary"]
            and row["output"] == report["steady"][0]["stock"]["output"],
            "output",
            folder,
        )


def frames(raw):
    """Index DWARF32 records without relying on readelf's pretty printing."""
    at = 0
    while at + 4 <= len(raw):
        (size,) = struct.unpack_from("<I", raw, at)
        if not size:
            check(not any(raw[at:]), "nonempty frame tail")
            return
        check(size >= 4 and at + size + 4 <= len(raw), "bad frame", at)
        yield at, raw[at : at + size + 4]
        at += size + 4
    check(at == len(raw), "truncated frame")


def verify_frames(obj, binary, addresses, *, cleanup=False, source=None):
    """Match by linked PC. GNU ld can merge CIEs and resize trailing DW_CFA_nop padding."""
    if source is None:
        source = elf.section(obj, ".eh_frame")[1]
    addr, data = elf.section(binary, ".eh_frame")
    entries = dict(frames(data))
    lookup = {}
    for pos, row in entries.items():
        if not any(row[4:8]):
            continue
        pc = addr + pos + 8 + struct.unpack_from("<i", row, 8)[0]
        lookup.setdefault(pc, []).append(pos)
    rel = elf.relocations(obj)[".rela.eh_frame"]
    if cleanup:
        reference = elf.section(obj, ".gcc_except_table")[1]
        lsda, table = elf.section(binary, ".gcc_except_table")
        origin = None
    seen = set()
    for pos, row in frames(source):
        if not pos:
            cie = row
            continue
        kind, name, delta = rel[pos + 8]
        key = addresses[name] + delta
        check(
            kind == "R_AARCH64_PREL32"
            and len(lookup.get(key, ())) == 1
            and key not in seen,
            "missing or duplicate unwind target",
            name,
        )
        seen.add(key)
        offset = lookup[key][0]
        linked = entries[offset]
        parent = offset + 4 - struct.unpack_from("<I", linked, 4)[0]
        actual = entries[parent]
        if cleanup:
            check(
                rel[pos + 17][:2] == ("R_AARCH64_PREL32", ".Llsda")
                and rel[19] == ("R_AARCH64_PREL32", ".Lpersonality", 0),
                "cleanup frame relocations",
            )
            cursor = (
                addr
                + offset
                + 17
                + struct.unpack_from("<i", linked, 17)[0]
                - lsda
                - rel[pos + 17][2]
            )
            if origin is None:
                origin = cursor
            check(
                cursor == origin
                and origin >= 0
                and table[origin : origin + len(reference)] == reference,
                "LSDA substitution",
                name,
            )
            check(
                addr + parent + 19 + struct.unpack_from("<i", actual, 19)[0]
                == addresses[".Lpersonality"],
                "personality substitution",
                name,
            )
            actual = actual[:19] + actual[23:]
            expected = cie[:19] + cie[23:]
            linked = linked[:17] + linked[21:]
            row = row[:17] + row[21:]
        else:
            expected = cie
        check(
            actual[4:].rstrip(b"\0") == expected[4:].rstrip(b"\0")
            and linked[12:].rstrip(b"\0") == row[12:].rstrip(b"\0"),
            "unwind instructions",
            name,
        )
    check(
        len(seen) * (2 if cleanup else 1) + int(cleanup) == len(rel),
        "unused frame relocation",
    )
    return len(seen)


def linked_text(obj, binary, names, anchor):
    """Compare one contiguous object against the executable, including patched instruction slots."""
    functions = elf.code(obj, names)
    actual = elf.code(binary, names, functions, anchor)
    base, text = elf.section(binary, ".text")
    start = actual[anchor][0] - functions[anchor][0]
    targets, relative = manifest.addresses(binary)
    for symbol, (offset, body) in actual.items():
        check(len(body) == len(functions[symbol][1]), "substituted function", symbol)
        targets[symbol] = {base + offset}
    raw = elf.section(obj, ".text")[1]
    linked = text[start : start + len(raw)]
    rel = elf.relocations(obj)[".rela.text"]
    fixed = bytearray(raw)
    for pos in rel:
        fixed[pos : pos + 4] = linked[pos : pos + 4]
    check(linked == fixed, "changed executable bytes", obj)
    if anchor == "main":
        # The cleanup executable didn't retain the discarded local symbol names.
        frame = elf.section(obj, ".eh_frame")[1]
        address, data = elf.section(binary, ".eh_frame")
        (origin,) = [pos for pos, row in frames(data) if row[:19] == frame[:19]]
        personality = (
            address + origin + 19 + struct.unpack_from("<i", data, origin + 19)[0]
        )
        offsets = {
            line.split()[7]: int(line.split()[1], 16)
            for line in elf.control.output("readelf", "-sW", obj).splitlines()
            if len(line.split()) == 8 and line.split()[6] == "2"
        }
        first = personality - offsets[".Lpersonality"]
        for symbol, offset in offsets.items():
            targets[symbol] = {first + offset}
        constants = bytearray(elf.section(obj, ".data.rel.ro")[1])
        for off, (kind, sym, delta) in elf.relocations(obj)[
            ".rela.data.rel.ro"
        ].items():
            value = manifest.one(targets, sym) + delta
            check(
                kind == "R_AARCH64_ABS64" and relative[first + off] == value,
                "cleanup constant",
                sym,
            )
            struct.pack_into("<Q", constants, off, value)
        base_data, table = elf.section(binary, ".data.rel.ro")
        check(
            table[first - base_data : first - base_data + len(constants)] == constants,
            "cleanup data changed",
        )
    elf.verify_relocations(binary, raw, linked, targets, rel, base + start)
    return {k: next(iter(v)) for k, v in targets.items() if len(v) == 1}


def stock_link(archive, record, tmp, *binaries):
    """Verify the actual stock lexer import in both links, including its call to the scanner."""
    (symbol,) = [
        s for s in record["imports"] if s.endswith("11rustc_lexer11first_token")
    ]
    members = elf.control.output("ar", "t", archive).splitlines()
    check(
        all(f.endswith(".rcgu.o") and "resident_gpu" not in f for f in members[2:]),
        "mixed stock archive",
    )
    obj = tmp / "stock-lexer.o"
    section = ".text." + symbol
    hits = []
    for member in members[2:]:
        obj.write_bytes(subprocess.check_output(["ar", "p", archive, member]))
        if section not in elf.control.output("objdump", "-h", obj).split():
            continue
        raw = elf.section(obj, section)[1]
        reloc = elf.relocations(obj)[".rela" + section]
        ((at, (kind, callee, delta)),) = reloc.items()
        check(
            kind == "R_AARCH64_CALL26"
            and callee.endswith("13advance_token")
            and not delta,
            "stock lexer call",
        )
        for binary in binaries:
            start, linked = elf.code(binary, {symbol})[symbol]
            addr = elf.section(binary, ".text")[0] + start
            targets, _ = manifest.addresses(binary)
            check(
                raw[:at] + raw[at + 4 :] == linked[:at] + linked[at + 4 :],
                "stock lexer body",
            )
            elf.verify_relocations(binary, raw, linked, targets, reloc, addr)
        hits.append(member)
    check(len(hits) == 1, "missing or duplicate stock lexer import")
    return hits[0]


def verify_trap(binary, trap, clone=None):
    data = bytearray(binary.read_bytes())
    text = elf.section(binary, ".text")[1]
    symbol = trap["symbol"]
    at = elf.code(binary, {symbol})[symbol][0] + data.index(text)
    check(
        data.count(text) == 1 and at == trap["offset"] and trap["exit"] == -5,
        "trap location",
        symbol,
    )
    if clone is not None:
        data[at : at + 4] = struct.pack("<I", 0xD4200000)
        check(data == clone.read_bytes(), "trap clone", clone)


def library(root, report, policy, release, archive, controls):
    row = report["traces"][policy]["row"]
    trace = root / "attempts" / row["tag"]
    receipt = read(trace / "receipt.json")
    obj = trace / "native.o"
    check(
        row["receipt"] == receipt
        and read(trace / "program.json") == row["program"]
        and digest(archive) == receipt["archive"] == row["program"]["archive"]
        and digest(archive.with_suffix(".rmeta")) == receipt["metadata"]
        and digest(obj) == receipt["object"]
        and digest(trace / "input.qin") == receipt["packet"]
        and digest(release)
        == row["binary"]
        == report["proof"][policy + "-native"]["release"],
        "crossed archive",
        policy,
    )
    members = elf.control.output("ar", "t", archive).splitlines()
    check(
        members == receipt["members"]
        and members[:2] == ["lib.rmeta", "lib.rmeta-link"]
        and len(members) == 3
        and members[-1].endswith(".resident_gpu.rcgu.o")
        and subprocess.check_output(["ar", "p", archive, members[-1]])
        == obj.read_bytes(),
        "unexpected library object",
        policy,
    )
    names = set(elf.graph.text_symbols(obj))
    check(
        names == {s for s in elf.graph.text_symbols(release) if s.startswith("gpu_")},
        "crossed native library symbols",
    )
    addresses = linked_text(obj, release, names, "gpu_rust_65")
    count = verify_frames(obj, release, addresses)
    check(count == 83 and len(names) == 108, "lexer coverage drift")
    for trap in row["traps"]:
        verify_trap(release, trap, trace / ("trap-" + trap["symbol"]))
    if policy == "typed":
        bad = bytearray(elf.section(obj, ".eh_frame")[1])
        bad[36] ^= 4
        reject(
            controls,
            "unwind range",
            "unwind instructions",
            lambda: verify_frames(obj, release, addresses, source=bad),
        )
    return dict(
        symbols=len(names),
        frames=count,
        archive=digest(archive),
        release=digest(release),
    )


def witness(body, events):
    """Follow actual cleanup branches from panic_fmt through both drops to resume."""
    (panic,) = [e for e in events if (e["target"] or "").endswith("9panic_fmt")]
    pc = panic["cleanup_offset"]
    seen = set()
    calls = []
    by_pc = {e["instruction"]: e for e in events}
    while pc not in seen:
        seen.add(pc)
        (word,) = struct.unpack_from("<I", body, pc)
        if word >> 26 == 5:  # B imm26
            pc += 4 * (((word & 0x3FFFFFF) ^ 0x2000000) - 0x2000000)
            continue
        if word == 0x94000000:
            calls.append(by_pc[pc]["target"])
            if calls[-1] == "_Unwind_Resume":
                break
        else:
            # ADD x15,sp,#slot / MOV x0,x15 build the argument to drop.
            # LDUR x0,[sp,#40] reloads the original exception before resume.
            check(
                word & ~(4095 << 10) == 0x910003EF or word in (0xAA0F03E0, 0xF84283E0),
                "unexpected cleanup instruction",
                hex(word),
            )
        pc += 4
    check(
        len(calls) == 3
        and "7Witness" in calls[0]
        and "6String" in calls[1]
        and calls[2] == "_Unwind_Resume",
        "cleanup path",
        calls,
    )
    return calls


def cleanup(base, tmp, runtime, controls):
    folder = base / "typed/cleanup"
    binary = executable(folder)
    source = (folder / "cleanup.rs").read_bytes()
    check(
        source == (base / "stock/cleanup-stock/cleanup.rs").read_bytes()
        and b"impl Drop for Witness" in source,
        "different witness source",
    )
    obj = tmp / "cleanup.o"
    obj.write_bytes(reply(folder)[0])
    owner = elf.Ownership(obj)
    packet = manifest.Packet(folder / "request")
    check(
        owner.names == {s for s, d in packet.items.items() if d[0] == 1},
        "cleanup inventory",
    )
    mono = {
        s: {"abi": packet.signature(packet.items[s])}
        for s in owner.names - runtime.keys()
    }
    summary = elf.unwind(obj, owner.functions, owner.reloc)
    calls = manifest.call_sites(obj, owner, packet, mono)
    check(manifest.adapters(owner, calls, mono) == runtime, "cleanup shims")
    addresses = linked_text(obj, binary, owner.names, "main")
    check(
        verify_frames(obj, binary, addresses, cleanup=True) == summary["frames"],
        "cleanup frames",
    )
    (main,) = [s for s in mono if s.endswith("8compiler4main")]
    events = calls[main]
    body = owner.functions[main][1]
    glue, _, _ = witness(body, events)
    (drop,) = calls[glue]
    (printer,) = calls[drop["target"]]
    check(
        "7Witness" in drop["target"] and printer["target"].endswith("7__eprint"),
        "missing witness destructor",
    )
    (first,) = [e for e in events if (e["target"] or "").endswith("9panic_fmt")]
    corrupt = bytearray(body)
    # Redirect execution around the witness drop to the same String cleanup.
    branch = next(
        i
        for i in range(first["cleanup_offset"], len(body), 4)
        if struct.unpack_from("<I", body, i)[0] >> 26 == 5
    )
    pc = first["cleanup_offset"]
    jump = struct.unpack_from("<I", body, branch)[0]
    struct.pack_into("<I", corrupt, pc, jump + (branch - pc) // 4)
    reject(controls, "skip witness", "cleanup path", lambda: witness(corrupt, events))
    return summary


def mutations(folder, record, tmp, controls):
    lines = (folder / "out").read_text().splitlines()
    llvm = (folder.parent / "llvm/out").read_text().splitlines()
    entries = [i for i, line in enumerate(lines) if line.startswith("GPU7_MONO")]
    first = entries[0]
    reject(
        controls,
        "missing placement",
        "placement accounting",
        lambda: inventory(lines[:first] + lines[first + 1 :], llvm, record),
    )
    reject(
        controls,
        "extra placement",
        "placement accounting",
        lambda: inventory(lines + [lines[first]], llvm, record),
    )
    extra = lines[first].split("\t")
    extra[-1] += " stale"
    reject(
        controls,
        "conflicting definition",
        "conflicting symbol",
        lambda: manifest.placements(lines + ["\t".join(extra)]),
    )
    swapped = lines.copy()
    a, b = entries[:2]
    x, y = lines[a].split("\t"), lines[b].split("\t")
    x[3], y[3] = y[3], x[3]
    swapped[a], swapped[b] = "\t".join(x), "\t".join(y)
    reject(
        controls,
        "swapped symbols",
        "symbol substitution",
        lambda: inventory(swapped, llvm, record),
    )
    # Alter one ABI code while leaving names, call targets and all counts intact.
    image = manifest.Packet(folder / "out.gpu7")
    caller, event = next(
        (k, e)
        for k, v in record["calls"].items()
        for e in v
        if e["target"] == "gpu_rust_63"
    )
    offset = image.items[caller][4] + 20 * event["pc"] + 1
    raw = bytearray(image.raw)
    struct.pack_into("<I", raw, 4 * offset, 8)
    mono = tmp / "altered"
    mono.write_text((folder / "out").read_text())
    mono.with_suffix(".gpu7").write_bytes(raw)
    path = tmp / "bad-abi"
    path.mkdir()
    reject(
        controls,
        "lexer return ABI",
        "lexer ABI",
        lambda: manifest.verify(path, folder / "native.o", executable(folder), mono),
    )


def audit(root):
    report = read(root / "results.json")
    identity = read(root / "identity.json")
    cfg = report["config"]
    check(
        read(root / "config.json")["config"] == cfg
        and cfg["pin"] == elf.control.PIN[:9]
        and identity["revision"] == elf.control.PIN
        and identity["rustc"] == cfg["stock"]
        and cfg["fork"] == identity["candidate"]["rustc"]
        and identity["candidate"]["revision"] == identity["fork"]["revision"]
        and digest(root / "core.out") == cfg["schema"],
        "compiler pin",
    )
    base = root / "proof"
    controls = {}
    result = dict(
        pin=cfg["pin"],
        fork=identity["fork"]["revision"],
        mutations=controls,
        failures=sorted(NEGATIVE),
        programs={},
        results_sha256=digest(root / "results.json"),
    )
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        for policy in ("stock", "typed", "resolved"):
            tag = (
                "steady-0-stock"
                if policy == "stock"
                else report["traces"][policy]["row"]["tag"]
            )
            release = root / "targets" / tag / "release/compiler"
            deps = release.parent / "deps"
            (archive,) = deps.glob("librustc_lexer-*.rlib")
            metadata = archive.with_suffix(".rmeta").read_bytes()
            check(
                metadata
                and subprocess.check_output(["ar", "p", archive, "lib.rmeta"]).count(
                    metadata
                )
                == 1,
                "metadata mismatch",
                policy,
            )
            cases = ["llvm", "native"]
            if policy == "typed":
                cases.extend([*NEGATIVE, "cleanup"])
            elif policy == "stock":
                cases.append("cleanup-stock")
            for case in cases:
                invocation(root, report, policy, case, tag, deps)
            folder = base / policy / "native"
            obj, hashes = reply(folder)
            check(
                obj == (folder / "native.o").read_bytes()
                and (folder / "request").read_bytes()
                == (folder / "out.gpu7").read_bytes(),
                "saved worker bytes",
            )
            saved = read(folder / "manifest/manifest.json")
            evidence = report["proof"][policy + "-native"]
            replay = tmp / policy
            replay.mkdir()
            binary = executable(folder)
            actual = manifest.verify(
                replay, folder / "native.o", binary, folder / "out"
            )
            check(
                actual == saved
                and all(
                    actual[k] == evidence[k]
                    for k in ("sha256", "functions", "cgus", "placements")
                ),
                "archived manifest changed",
                policy,
            )
            inventory(
                (folder / "out").read_text().splitlines(),
                (folder.parent / "llvm/out").read_text().splitlines(),
                saved,
            )
            symbols = elf.graph.text_symbols(binary)
            check(
                all(s in saved["mono"] for s in symbols if "8compiler" in s),
                "extra LLVM compiler body",
            )
            (main,) = [s for s in actual["mono"] if s.endswith("8compiler4main")]
            check(
                [r["symbol"] for r in evidence["traps"]] == ["main", main],
                "entry probe",
                policy,
            )
            for trap in evidence["traps"]:
                verify_trap(binary, trap)
            summary = result["programs"][policy] = {
                k: saved[k] for k in ("cgus", "placements", "functions", "unwind")
            }
            summary.update(
                imports=len(saved["imports"]),
                runtime=len(saved["runtime"]),
                deps=evidence["deps"],
            )
            if policy == "stock":
                check(
                    digest(release) == report["steady"][0]["stock"]["binary"]
                    and not any(s.startswith("gpu_") for s in symbols),
                    "stock executable",
                )
                summary["lexer_member"] = stock_link(
                    archive, actual, tmp, binary, release
                )
            else:
                physical = report["traces"][policy]["row"]["physical"]
                check(
                    hashes == (physical["request"], physical["object"])
                    and digest(binary) == digest(release),
                    "trace ownership",
                    policy,
                )
                summary["lexer"] = library(
                    root, report, policy, release, archive, controls
                )
            if policy == "typed":
                mutations(folder, saved, tmp, controls)
                result["cleanup"] = cleanup(base, tmp, saved["runtime"], controls)
    result["scope"] = (
        "Archived AArch64 bytes and recorded process outcomes. No device replay or indirect dispatch proof."
    )
    return result


if __name__ == "__main__":
    print(json.dumps(audit(Path(sys.argv[1])), indent=2))
