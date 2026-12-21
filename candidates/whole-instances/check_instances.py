"""Complete-library generic MIR specialization from independent rustc drivers on GX10."""
from array import array
from collections import Counter
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import time

from probe import patch, require_trap

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "whole-backend"))
import check
import harden
from check import control, require, sha, WORKER


def compile_lib(root, name, source, mode):
    folder = root / mode
    folder.mkdir()
    rustc = control.RUSTC if mode.startswith("pristine") else check.RUSTC
    cmd = [rustc, "--edition=2015", "--crate-name", name, "--crate-type=lib",
           "--emit=dep-info,metadata,link", "-O", "-Cembed-bitcode=no", "-Ccodegen-units=16",
           "-Cstrip=debuginfo", "--out-dir", folder, source]
    if name == "unicode_xid":
        cmd.extend(["--cfg", 'feature="default"', "--cap-lints", "allow"])
    backend = {"gpu": WORKER, "llvm": "llvm", "oracle": "llvm"}.get(mode)
    if mode == "record":
        backend = check.capture(folder)
        cmd.append("-Ztime-passes")
    if mode in ("pristine-mono", "oracle", "record"):
        cmd.append("-Zprint-mono-items=yes")
    if mode == "pristine-mono":
        cmd.extend(["-Zdump-mir=Inline", f"-Zdump-mir-dir={folder}/mir"])
    if mode == "oracle":
        # Include every native definition for symbol reconciliation, before LLVM DCE.
        cmd.extend(["-Cno-prepopulate-passes", "-Zinline-llvm=no"])
    env = check.env_for(folder, name, backend)
    if backend:
        env["RUSTC_GPU_INSTANCES"] = "1"
    (folder / "command.json").write_text(json.dumps(list(map(str, cmd))))
    elapsed = check.run(folder, cmd, env=env)
    return folder / f"lib{name}.rlib", elapsed


def member(archive):
    members = check.members(archive)
    require(len(members) == 3 and set(members[:2]) == {"lib.rmeta", "lib.rmeta-link"}
            and members[2].endswith(".resident_gpu.rcgu.o"), members)
    return subprocess.check_output(["ar", "p", archive, members[2]])


def symbols(path):
    out = subprocess.check_output(["nm", "--defined-only", path], text=True,
                                  stderr=subprocess.PIPE)
    return {f[2] for row in out.splitlines() if len(f := row.split()) == 3
            and f[1].lower() in ("t", "d", "r") and f[2].startswith("_R")}


def mono(archive):
    return sorted(line for line in (archive.parent / "stdout").read_text().splitlines()
                  if line.startswith("MONO_ITEM "))


def check_client(archive, client, expected):
    folder = archive.parent
    rustc = control.RUSTC if folder.name == "pristine" else check.RUSTC
    binary = folder / "client"
    subprocess.run([rustc, "-O", "--edition=2021", "--extern", f"subject={archive}",
                    "-o", binary, client], check=True, env=check.env_for(folder), timeout=120)
    start = time.monotonic_ns()
    values = subprocess.check_output([binary], timeout=30)
    elapsed = time.monotonic_ns() - start
    (folder / "values").write_bytes(values)
    require(expected is None or expected == values, f"wrong result {folder}")
    return values, dict(runtime_ns=elapsed, executable=binary.stat().st_size,
                        rlib=archive.stat().st_size, result=sha(values))


def duplicate_roots(root):
    """Two exported leaves. No incoming edge, missing key or orphan can mask duplicate keys."""
    root.mkdir()
    source = root / "lib.rs"
    source.write_text("pub fn alpha(a:u64)->u64{a} pub fn beta(a:u64)->u64{a}")
    compile_lib(root, "leaf", source, "record")
    w = array("I", (root / "record/request").read_bytes())
    require(w[2] == 2 and w[6] == w[18] == 1, "expected two leaves")
    a, b = w[17], w[29]
    require(w[a+2] == w[b+2] == 1 and w[a+1] == w[b+1] and
            w[w[a]:w[10]+20*w[11]] == w[w[b]:w[22]+20*w[23]], "unequal leaf templates")
    # Use one shared body and block table, retaining separate names,
    # destinations, scratch offsets and ABI rows.
    w[b], w[22], w[27] = w[a], w[10], w[15]
    unique = w[:]
    unique[b+1] += 1
    control_reply = subprocess.check_output([WORKER], input=unique.tobytes(), timeout=30)
    require(control_reply[:-16] == (root / "record/reply").read_bytes()[:-16],
            "sharing the leaf body changed its object")
    result = subprocess.run([WORKER], input=w.tobytes(), capture_output=True, timeout=30)
    require(result.returncode == 1 and not result.stdout and
            b"instance specialization rejected symbol=1 code=8\n" in result.stderr, result.stderr)
    (root / "duplicate").write_bytes(w.tobytes())
    return w.tobytes()


def mutate(directory, request, name):
    """Keep every template intact. Corrupt only an instance key or root bit."""
    words = array("I", request)
    functions = [i for i in range(6, 6 + 12 * words[2], 12) if words[i] == 1]
    rows = [words[i + 11] for i in functions]
    groups = Counter(words[i] for i in rows)
    first = next(i for i in rows if groups[words[i]] > 1)
    groups = sorted(groups.values())
    require(groups == ([1] * 10 + [2] if name == "unicode_xid" else [1] * 5 + [3, 3]),
            f"shared template multiplicities {groups}")

    def negative(key, index, value, codes):
        w = words[:]
        w[index] = value
        result = subprocess.run([WORKER], input=w.tobytes(), capture_output=True, timeout=30)
        err = result.stderr.decode()
        require(result.returncode == 1 and not result.stdout and
                "instance specialization rejected" in err and
                any(f"code={c}\n" in err for c in codes), (key, err))
        return err.strip()

    return dict(groups=groups,
                roots=sum(words[i + 2] for i in rows),
                missing=negative("missing", first+1, 0xffffffff, (1, 4)),
                orphan=negative("orphan", next(i for i in rows if words[i+2])+2, 0, (4,)),
                malformed=negative("type", words[first], 0xffffffff, (2, 7)))


def fixture_values():
    out = bytearray()
    for a in range(65536):
        for second in (False, True):
            x = (a ^ (65535 if second else 0)) * 0x1000100010001
            out.extend(struct.pack("<BBBHQ", 7 if second else a & 255, second, x & 255,
                                   x & 65535, x))
    return bytes(out)


def evidence(root, name, source, client):
    root.mkdir()
    stock, _ = compile_lib(root, name, source, "pristine-mono")
    oracle, _ = compile_lib(root, name, source, "oracle")
    expected = None if name == "unicode_xid" else fixture_values()
    stats = {}
    for mode in ("pristine", "disabled", "llvm", "gpu"):
        archive, ns = compile_lib(root, name, source, mode)
        expected, stats[mode] = check_client(archive, client, expected)
        stats[mode]["rustc_ns"] = ns
    capture, _ = compile_lib(root, name, source, "record")
    folder = capture.parent
    data = (folder / "request").read_bytes()
    reply = (folder / "reply").read_bytes()
    obj = member(archive)
    require(obj == member(capture) == reply[:-16], "wrong resident archive")
    path = folder / "result.o"
    path.write_bytes(obj)
    disasm = control.output("objdump", "-dr", path)
    (folder / "disassembly").write_text(disasm)
    names = symbols(path)
    require(mono(capture) == mono(oracle) and len(names) == len(mono(oracle)),
            f"mono inventory differs {mono(oracle)} {mono(capture)}")
    require(symbols(oracle) == names, f"unmatched symbols {symbols(oracle) ^ names}")
    binary = archive.parent / "client"
    require(names <= symbols(binary), f"missing definitions {names - symbols(binary)}")
    (folder / "client.asm").write_text(control.output("objdump", "-d", binary))
    log = (folder / "stderr").read_text()
    require("LLVM_passes" not in log and "GPU specialized" in log, log)
    (line,) = [row for row in log.splitlines() if row.startswith("GPU whole ")]
    metrics = dict(t.split("=") for t in line.split()[2:])
    metrics["host"] = [row for row in log.splitlines() if re.search(
        r"GPU instances|type_check_crate|MIR_checking|mono_item|monomorphization|partition_and|generate_crate_metadata|link_rlib",
        row)]
    metrics.update(stock=mono(stock), matched=mono(oracle), binary=stats, request=sha(data),
                   object=sha(obj), symbols=sorted(names), mutation=mutate(folder, data, name))
    if name == "unicode_xid":
        require(len(expected) == 1112064 and len(mono(stock)) == 12 and len(names) == 14, stats)
        require(not any("is_xid_" in s for s in symbols(stock)), "unexpected stock predicate")
        before = [f for f in (stock.parent / "mir").glob("*Inline.before.mir")
                  if "binary_search_by" in f.read_text()]
        require(before, "pre-inlining search call missing")
        metrics["pre_inline"] = [str(p.relative_to(root)) for p in before]
        reloc = control.output("readelf", "-rW", path)
        require(reloc.count("R_AARCH64_ABS64") == 2, reloc)
        metrics["traps"] = []
        for suffix in ("is_xid_start", "is_xid_continue", "binary_search_by"):
            (symbol,) = [s for s in names if suffix in s]
            metrics["traps"].append(require_trap(binary, folder / suffix, symbol))
            if suffix.startswith("is_xid_"):
                wrong = folder / f"wrong-{suffix}"
                patch(binary, wrong, symbol, trap=False)
                changed = subprocess.check_output([wrong], timeout=30)
                require(len(changed) == len(expected) and changed != expected, "mutation missed")
                metrics[suffix + "_mismatches"] = sum(x != y for x, y in zip(expected, changed))
    metrics["profile"] = check.profile(folder, metrics, early=True, memory=True, instances=True)
    metrics["sanitizer"] = harden.replay(folder, data, reply)
    return metrics


def main():
    root = check.begin("whole-instances-")
    results = {"duplicate": sha(duplicate_roots(root / "duplicate"))}
    for name, source, client in [
        ("unicode_xid", check.unicode_source("unicode-xid", "0.2.6"), "client.rs"),
        ("choose", HERE / "choose.rs", "choose_client.rs"),
    ]:
        results[name] = evidence(root / name, name, source, HERE / client)
        (root / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(root / "results.json")


if __name__ == "__main__":
    main()
