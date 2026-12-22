"""Reprofile the frozen Cargo binaries and the static raw-source executable on one core."""

from collections import Counter
import json
import os
from pathlib import Path
import random
import re
import runpy
import shutil
from statistics import median
import struct
import subprocess
import sys
import tempfile
from time import monotonic_ns
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
R = HERE.parents[1] / "runs"
screen = SimpleNamespace(**runpy.run_path(str(HERE.parent / "graph-codegen/run.py")))
require = screen.require

# Frozen evidence E-4c7817c5, E-84ab5ddc and E-a31fd874. Only after matching
# all device text can the separate debug inventory be used to name PCs.
PIN = {
    "stock": "9f808d0cd1404cfff23eb5982ede46c857a2390fd3c7eb9d3109b6a22c67a2b9",
    "prior": "d72eab2127b8ebd2533831f5c77b01caaf7f96d1ea995354ccdefaebc9bb1668",
    "direct": "68cf83294d711404d4960eb418782937e26e84f9aa0e0c6b0e554c6bc09fee84",
    "native.o": "2a2d7f6d51890f249baeaca2a77a3ecdf2e2637d188fc5fdc8f9e532df65be07",
    "product.json": "542a665f410beeed6505e7961941cc99340332ada4571c12d97e9d41a7d4008d",
}
ROOTS = ("tokenize", "tokenize::{closure#0}", "first_token", "{impl#1}::advance_token")
BASE = 0x400000
LEXER = 1024
XID = LEXER + 65536


def spans(folder):
    obj = folder / "native.o"
    before, size = screen.text_section(obj)
    text = obj.read_bytes()[before : before + size]
    image = (folder / "direct").read_bytes()
    after = image[LEXER : LEXER + size]
    relocs = subprocess.check_output(["readelf", "-rW", obj], text=True)
    offsets = [
        int(k, 16)
        for k in re.findall(r"^([0-9a-f]+)\s+\S+\s+R_AARCH64_CALL26", relocs, re.M)
    ]
    changed = [i for i in range(0, size, 4) if text[i : i + 4] != after[i : i + 4]]
    require(changed == offsets and len(offsets) == 2, (changed, offsets))
    for k in offsets:
        word = struct.unpack_from("<I", after, k)[0]
        dest = LEXER + k + 4 * (word & 0x3FFFFFF)
        require(word >> 26 == 37 and XID <= dest < XID + 16384, dest)
    rows = json.loads((folder / "product.json").read_text())["owners"]
    begin = LEXER
    result = []
    for b in rows:
        require(
            b["symbol"] and b["words"] and LEXER + 4 * b["word"] == begin, b["path"]
        )
        end = begin + 4 * b["words"]
        result.append((BASE + begin, BASE + end, b["path"]))
        begin = end
    require(
        len(rows) == 74
        and begin == LEXER + size
        and set(ROOTS) <= {i[2] for i in result},
        "inventory",
    )
    return result


def samples(folder, exe):
    intervals = spans(folder)
    sampler = folder / "sampler"
    subprocess.run(
        [
            "gcc",
            "-O2",
            "-Wall",
            "-Wextra",
            "-Werror",
            HERE / "sampler.c",
            "-o",
            sampler,
        ],
        check=True,
    )
    p = subprocess.run(
        [sampler, exe, screen.cases["scaled"]], capture_output=True, timeout=40
    )
    require(
        p.returncode == 0 and p.stdout == b"30721\n" * 100,
        (p.returncode, p.stderr[-300:]),
    )
    (folder / "pcs.log").write_bytes(p.stderr)
    require(len(p.stderr.splitlines()) == 100, "sample count")
    pcs = Counter(int(pc, 16) for pc in p.stderr.split())
    data = exe.read_bytes()
    dis = subprocess.check_output(
        [
            "objdump",
            "-D",
            "-b",
            "binary",
            "-m",
            "aarch64",
            f"--adjust-vma={BASE}",
            "--start-address=0x400080",
            f"--stop-address={intervals[-1][1]}",
            exe,
        ],
        text=True,
    )
    (folder / "linked.s").write_text(dis)
    insns = {
        int(at, 16): mnemonic
        for at, mnemonic in re.findall(
            r"^\s*([0-9a-f]+):\s+[0-9a-f]{8}\s+(\S+)", dis, re.M
        )
    }
    by_owner = Counter()
    by_insn = Counter()
    for pc, n in pcs.items():
        require(BASE + 128 <= pc < BASE + len(data) and pc % 4 == 0, pc)
        owner = next((key for lo, hi, key in intervals if lo <= pc < hi), None)
        if owner is None:
            require(pc < BASE + LEXER or pc >= BASE + XID, pc)
            owner = "entry" if pc < BASE + LEXER else "unicode"
        by_owner[owner] += n
        by_insn[insns.get(pc, "outside disassembly")] += n
    require(pcs.total() > 500, pcs.total())
    ratio = sum(by_owner[k] for k in ROOTS) / pcs.total()
    print(
        "sampled", pcs.total(), ratio, by_owner.most_common(9), by_insn.most_common(6)
    )
    return dict(
        total=pcs.total(),
        roots=ratio,
        owners=by_owner,
        opcodes=by_insn,
        spans=intervals,
    )


def execute(path, text):
    # The outer recipe owns the watchdog. A timed Python wait after pipe
    # closure can insert a full millisecond on these sub-millisecond runs.
    start = monotonic_ns()
    res = subprocess.run([path, text], env={}, capture_output=True)
    elapsed = monotonic_ns() - start
    require(res.returncode == 0 and not res.stderr, (path, res.stderr[:300]))
    return elapsed, res.stdout


def measure(paths):
    rng = random.Random(screen.SEED + 1)
    result = {}
    for name, text in screen.cases.items():
        expected = execute(paths["stock"], text)[1]
        if name == "scaled":
            require(expected == b"30721\n", expected)
        groups = []
        for order in screen.balanced(rng, list(paths)):
            sample = {}
            for key in order:
                runs = []
                for _ in range(5):
                    ns, out = execute(paths[key], text)
                    require(out == expected, (name, key, out, expected))
                    runs.append(ns)
                sample[key] = runs
            groups.append(sample)
        ratios = screen.paired(groups, list(paths), median, "stock")
        result[name] = dict(expected=expected.decode(), groups=groups, ratios=ratios)
        print(
            name,
            {
                k: (round(v["median_ms"], 3), round(v["ratio"], 3))
                for k, v in ratios.items()
            },
        )
    return result


def controls(out):
    # E-fa8e51ed contains the pre-optimization executables and original debug
    # inventory. Extract only the pinned members, verify before execution.
    archive = (
        HERE.parents[1]
        / "hyp/assets/2253edf8b7582fafe69e503eeee75774195d6c064228caec0d9a0eec4a53ad28"
    )
    if archive.exists():
        require(screen.digest(archive) == archive.name, "archive drift")
        for name in PIN:
            data = subprocess.check_output(["tar", "--zstd", "-xOf", archive, name])
            (out / name).write_bytes(data)
            (out / name).chmod(0o700 if name in ("stock", "direct", "prior") else 0o600)
    else:
        for name in PIN:
            shutil.copy2(R / "runtime-188-controls" / name, out / name)
    for name, digest in PIN.items():
        require(screen.digest(out / name) == digest, name)
    return {k: out / k for k in ("stock", "prior", "direct")}


def compare(root):
    report = json.loads((root / "results.json").read_text())
    out = root / "runtime"
    out.mkdir()
    paths = controls(out)
    paths["registers"] = root / "valid-gpu/0/program-0"
    valid = report["valid"]
    binary = screen.digest(paths["registers"])
    words = valid["gpu"]["lexer_words"]
    require(
        binary != PIN["direct"] and 0 < words < 16384, "unchanged or malformed output"
    )
    for dev in ("cpu", "gpu"):
        require(
            valid[dev]["hashes"]["original"] == binary
            and valid[dev]["lexer_words"] == words,
            dev,
        )
    sizes = {}
    for key, path in paths.items():
        segments = subprocess.check_output(["readelf", "-lW", path], text=True)
        (rx,) = [
            row.split()[4]
            for row in segments.splitlines()
            if row.strip().startswith("LOAD") and "R E" in row
        ]
        sizes[key] = dict(file=path.stat().st_size, rx_segment=int(rx, 16))
        if key in ("direct", "registers"):
            # Images have no section table. Count actual emitted lexer words,
            # excluding the reserved padding and the separately linked tables.
            sizes[key]["lexer_text"] = (
                4 * words
                if key == "registers"
                else screen.text_section(out / "native.o")[1]
            )
        elif key == "stock":
            sizes[key]["elf_text"] = screen.text_section(path)[1]
    print("sizes", sizes)
    os.sched_setaffinity(0, {6})
    require(os.sched_getaffinity(0) == {6}, "wrong core")
    results = measure(paths)
    ratio = screen.paired(results["scaled"]["groups"], list(paths), median, "direct")[
        "registers"
    ]
    require(
        screen.digest(paths["registers"]) == binary
        and all(screen.digest(out / k) == v for k, v in PIN.items()),
        "input drift",
    )
    with (out / "results.json").open("x") as f:
        json.dump(
            dict(
                results=results,
                core=6,
                seed=screen.SEED + 1,
                wait="blocking",
                pins=dict(PIN, registers=binary),
                sizes=sizes,
                scaled_vs_direct=ratio,
            ),
            f,
            indent=2,
        )
    print("scaled vs direct", ratio)
    print(out / "results.json")


def main():
    out = Path(tempfile.mkdtemp(dir=R, prefix="lexer-runtime-"))
    print(out)
    paths = controls(out)
    identity = screen.g.c.preflight()
    os.sched_setaffinity(0, {6})
    require(os.sched_getaffinity(0) == {6}, "wrong core")
    results = measure(paths)
    os.sched_setaffinity(0, {5})
    profile = samples(out, paths["direct"])
    require(all(screen.digest(out / k) == v for k, v in PIN.items()), "input drift")
    with (out / "results.json").open("x") as f:
        json.dump(
            dict(identity=identity, pins=PIN, core=6, results=results, profile=profile),
            f,
            indent=2,
            default=str,
        )
    print(out / "results.json")


if __name__ == "__main__":
    if len(sys.argv) == 2:
        compare(Path(sys.argv[1]))
    else:
        main()
