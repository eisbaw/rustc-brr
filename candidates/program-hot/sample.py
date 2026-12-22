"""Sample a trusted GX10 executable independently of uninstrumented timing."""

import bisect
import collections
import hashlib
import json
import os
from pathlib import Path
import subprocess


def build_sampler(out):
    so = (out / "sampler.so").resolve()
    subprocess.run(
        [
            "gcc",
            "-O2",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-fPIC",
            "-shared",
            Path(__file__).with_name("sampler.c"),
            "-o",
            so,
            "-lrt",
        ],
        check=True,
    )
    return so


def symbols(exe):
    table = {}
    rows = subprocess.check_output(["nm", "-nS", "--defined-only", exe], text=True)
    for row in rows.splitlines():
        fields = row.split(maxsplit=3)
        if len(fields) == 4 and fields[2] in "TtWw":
            address, length, _, symbol = fields
            table[int(address, 16)] = (int(length, 16), symbol)
    if not table:
        raise RuntimeError(f"No text symbols in {exe}")
    return table


def sample(exe, sampler, text, expected, repeats=100):
    exe = exe.resolve()
    env = dict(os.environ, LD_PRELOAD=str(sampler))
    counts = collections.Counter()
    runs = []
    for _ in range(repeats):
        run = subprocess.run([exe, text], env=env, capture_output=True, timeout=10)
        if (
            run.returncode
            or run.stdout != expected
            or not run.stderr.startswith(b"PC157 ")
        ):
            raise RuntimeError((run.returncode, run.stdout, run.stderr[:500]))
        _, bias, n, *pcs = run.stderr.split()
        if len(pcs) != int(n):
            raise RuntimeError("truncated sample stream")
        runs.append([int(bias, 16), len(pcs)])
        counts.update(int(pc, 16) for pc in pcs)
    table = symbols(exe)
    starts = sorted(table)
    totals = collections.Counter()
    blocks = collections.Counter()
    for pc, n in counts.items():
        idx = bisect.bisect_right(starts, pc) - 1
        start = starts[idx]
        size, name = table[start]
        if idx < 0 or pc - start >= size:
            totals["unmapped"] += n
        else:
            totals[name] += n
            blocks[f"{name}+0x{(pc - start) & ~63:x}"] += n
    if counts.total() <= totals["unmapped"]:
        raise RuntimeError("no mapped samples")
    return dict(
        exe=str(exe),
        sha256=hashlib.sha256(exe.read_bytes()).hexdigest(),
        total=counts.total(),
        runs=runs,
        symbols=dict(totals.most_common()),
        blocks=dict(blocks.most_common()),
        pcs={hex(pc): n for pc, n in counts.most_common()},
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("exe", type=Path, nargs="+")
    parser.add_argument("--repeats", type=int, default=100)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    sampler = build_sampler(args.out)
    text = "fn main() { let answer = 42; } " * 2048
    expected = b"30721\n"
    for index, exe in enumerate(args.exe):
        result = sample(exe, sampler, text, expected, args.repeats)
        (args.out / f"{index}.json").write_text(json.dumps(result, indent=2))
        total = result["total"]
        print(exe, total)
        for key in ["symbols", "blocks", "pcs"]:
            print(key)
            for name, count in list(result[key].items())[:12]:
                print(f"{count / total:6.1%}", name[:95], name[95:][-15:])
