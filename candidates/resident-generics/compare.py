"""Check the batch offline. No oracle values enter either timed implementation."""

from collections import Counter
import array
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "resolved-declarations"))
from image import Image

NAMES = "? bool char str ! usize isize u8 u16 u32 u64 u128 i8 i16 i32 i64 i128 f32 f64".split()
CONFLICT = 2**32 - 2
CRATES = ("rustc_lexer", "itertools", "serde_core")


def shape(word):
    prefix = ""
    refs, code = divmod(word, 1 << 24)
    while refs:
        refs, mode = divmod(refs, 4)
        if mode not in (1, 2):
            raise ValueError(word)
        prefix += "&" if mode == 1 else "&mut "
    if code >= 2 << 20:
        return prefix + "A0." + str(code - (2 << 20))
    if code >= 1 << 20:
        return prefix + "P" + str(code - (1 << 20))
    if code >= 256:
        return prefix + "T" + str(code - 256)
    if not code:
        raise ValueError(word)
    return prefix + NAMES[code]


def compare(inputs, root, result):
    raw = array.array("I", result.read_bytes())
    summary = {}
    base = 0
    for name in CRATES:
        q = Image(inputs / (name + "-declarations") / "input.qin")
        stock = {}
        for line in (root / (name + ".txt")).read_text().splitlines():
            owner, local, lo, hi, ty = line.split(" ", 4)
            key = tuple(map(int, (owner, local, lo, hi)))
            if key in stock:
                raise ValueError(key)
            stock[key] = ty
        counts, groups = Counter(), Counter()
        owners, mismatches = set(), []
        for i, n in enumerate(q.nodes):
            value = raw[base + i]
            if value >= CONFLICT:
                raise ValueError((name, i, value))
            if q.text(n[6]) != "Expr":
                continue
            key = n[0], n[1], n[3], n[4]
            actual = stock.pop(key)
            counts["expressions"] += 1
            if not value:
                counts["unknown"] += 1
                continue
            inferred = shape(value)
            if actual != inferred:
                mismatches.append((i, q.text(n[7]), q.text(n[8]), actual, inferred))
                continue
            owners.add(n[0])
            counts["matched"] += 1
            groups[q.text(n[7])] += 1
            if inferred.startswith("&"):
                counts["references"] += 1
            if "P" in inferred:
                counts["param"] += 1
        if stock or not counts["matched"] or not counts["param"]:
            raise ValueError((name, len(stock), counts))
        summary[name] = dict(
            nodes=len(q.nodes),
            bodies=len(q.bodies),
            owners_with_facts=len(owners),
            **counts,
            operations=groups,
            errors=len(mismatches),
            examples=mismatches[:5]
        )
        base += len(q.nodes)
    if base != len(raw):
        raise ValueError("trailing data")
    return summary


if __name__ == "__main__":
    summary = compare(*map(Path, sys.argv[1:]))
    print(summary)
    if any(row["errors"] for row in summary.values()):
        raise SystemExit("stock type mismatch")
