"""Static client inventory and repeated public API cost on GX10."""

import random
import re
from pathlib import Path
from statistics import median
import subprocess
from inputs import STOCK, invoke, require, sha

HERE = Path(__file__).resolve().parent


def inventory(folder, client, graph):
    exe = folder / ("exe-" + client)
    text = subprocess.check_output(["size", "-A", exe], text=True)
    size = int(re.search(r"^\.text\s+(\d+)", text, re.M)[1])
    indirect = []
    for symbol, body in graph.body.items():
        for call in re.findall(r"\b(?:call|invoke) [^@\n]*?%([-\w.]+)\(", body):
            indirect.append([graph.by_symbol[symbol], call])
    # Inspect the final linked text too. Summarize immediate stack decrements,
    # including pre-indexed stores. This is not a dynamic stack high-water mark.
    asm = subprocess.check_output(
        ["objdump", "-d", "-C", "-j", ".text", exe], text=True
    )
    frames = []
    branches = []
    for name, body in re.findall(
        r"^[0-9a-f]+ <(.+?)>:\n(.*?)(?:\n\n|\Z)", asm, re.M | re.S
    ):
        if not re.search(r"rustc_lexer|gpu_rust_|client::|novel::", name):
            continue
        stores = [
            int(n, 0) for n in re.findall(r"\[sp,\s*#-(0x[0-9a-f]+|\d+)\]!", body)
        ]
        subs = [
            int(n, 0) << (12 if shift else 0)
            for n, shift in re.findall(
                r"\bsub\s+sp,\s*sp,\s*#(0x[0-9a-f]+|\d+)(,\s*lsl #12)?", body
            )
        ]
        frames.append([name, sum(stores + subs)])
        branches.extend(
            [name, op, reg] for op, reg in re.findall(r"\b(blr|br)\s+(x\d+)\b", body)
        )
    require(frames and max(n for _, n in frames) > 0, (exe, "missing stack data"))
    return dict(
        binary_bytes=exe.stat().st_size,
        text_bytes=size,
        llvm_indirect=indirect,
        stack_decrements=frames,
        indirect=branches,
    )


def build(root, folder, flags):
    archive = folder / "librustc_lexer.rlib"
    frozen = sha(archive.read_bytes())
    exe = folder / "scaled"
    us, _ = invoke(
        folder,
        "scaled-build",
        [
            STOCK,
            *flags,
            HERE / "scaled.rs",
            "--extern",
            f"rustc_lexer={archive}",
            "-L",
            f"dependency={root}",
            "-o",
            exe,
        ],
    )
    require(frozen == sha(archive.read_bytes()), archive)
    return dict(archive=frozen, exe=sha(exe.read_bytes()), build_us=us)


def scaled(a, b, seed):
    rng = random.Random(seed)
    paths = {"base": a / "scaled", "candidate": b / "scaled"}

    def run(name):
        digest, ns = map(
            int, subprocess.check_output([paths[name]], timeout=10).split()
        )
        require(ns > 0 and digest != 0, paths[name])
        return digest, ns

    expected = run("base")[0]
    require(run("candidate")[0] == expected, paths)
    order = [["base", "candidate"], ["candidate", "base"]] * 5
    rng.shuffle(order)
    samples = []
    for pair in order:
        row = {}
        for name in pair:
            digest, ns = run(name)
            require(digest == expected, (paths[name], digest, expected))
            row[name] = ns
        samples.append(row)
    ratios = [s["candidate"] / s["base"] for s in samples]
    boot = sorted(median(rng.choices(ratios, k=10)) for _ in range(10000))
    return dict(
        seed=seed,
        order=order,
        digest=expected,
        elapsed_ns=samples,
        ratio=median(ratios),
        ci95=[boot[249], boot[9749]],
    )
