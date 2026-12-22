"""Compare complete monomorphization keys, direct calls and paired client runtime."""

from collections import Counter
import random
import re
from statistics import median
import subprocess
import time


def llvm_name(key):
    """Translate rustc's verbose key spelling to the demangled definition comment.

    Keep references, concrete types and generic arguments. Only accept unique
    matches among actual added definitions. Retain the raw key in each record.
    """
    name = key.split(" - shim(")[0]
    name = re.sub(r"fn\(char\) -> u8 \{([^}]+)\}", r"\1", name)
    name = name.replace("::<'{erased}>::", "::").replace("<'{erased}>", "")
    name = name.replace("::<'{erased}, ", "<").replace("&'{erased} ", "&")
    name = name.replace("std::", "core::")
    for old, new in (
        ("core::str::Chars", "core::str::iter::Chars"),
        ("core::iter::Iterator", "core::iter::traits::iterator::Iterator"),
        ("core::slice::Iter", "core::slice::iter::Iter"),
        ("core::ops::FnOnce", "core::ops::function::FnOnce"),
        ("core::ops::Index", "core::ops::index::Index"),
        ("core::ops::RangeFrom", "core::ops::range::RangeFrom"),
        ("core::slice::SliceIndex", "core::slice::index::SliceIndex"),
    ):
        name = name.replace(old, new)
    name = re.sub(
        r"^core::(?:str::traits|cmp::impls)::<impl (.+) for (.+)>::",
        r"<\2 as \1>::",
        name,
    )
    name = re.sub(r"^core::(?:str|char::methods)::<impl (.+)>::", r"<\1>::", name)
    name = re.sub(
        r"^(rustc_lexer::unescape::Mode|core::str::iter::Chars|core::slice::iter::Iter<.+>)::",
        r"<\1>::",
        name,
    )
    return re.sub(
        r"^core::result::Result::<(.+)>::map::",
        r"<core::result::Result<\1>>::map::",
        name,
    )


def edges(counts):
    return [[a, b, n] for (a, b), n in sorted(counts.items())]


def callers(extra, new_defs, actual):
    indexed = Counter(map(llvm_name, extra))
    rows = []
    for key in extra:
        name = llvm_name(key)
        matched = new_defs[name] == indexed[name] == 1
        rows.append(
            dict(
                key=key,
                lexer=key.startswith(("rustc_lexer::", "<rustc_lexer::")),
                symbol=name if matched else None,
                callers=sorted(
                    [a, n] for (a, b), n in actual.items() if matched and b == name
                ),
            )
        )
    return rows


def compare(folder, client, spec, stock, baseline, LLVM):
    graph = LLVM(folder / (client + ".ll"))
    actual = graph.stock_edges()
    reference = stock.stock_edges()
    new_defs = Counter(graph.by_symbol.values()) - Counter(stock.by_symbol.values())
    extra = callers(spec["added"], new_defs, actual)
    before = set(baseline["added"])
    after = set(spec["added"])
    return dict(
        extra=extra,
        unmatched=[r["key"] for r in extra if not r["symbol"]],
        lexer=sum(r["lexer"] for r in extra),
        other=sum(not r["lexer"] for r in extra),
        missing=spec["missing"],
        removed=sorted(before - after),
        retained=sorted(before & after),
        introduced=sorted(after - before),
        missing_calls=edges(reference - actual),
        added_calls=edges(actual - reference),
    )


def quality(stock, folder, client, seed, *, timeout=8):
    """Ten balanced fresh process pairs. Compare paired ratios to PRD's 5% bound."""
    rng = random.Random(seed)
    expected = (stock / (client + ".out")).read_bytes()

    def sample(d):
        exe = d / ("exe-" + client)
        start = time.monotonic_ns()
        result = subprocess.run([exe], capture_output=True, timeout=timeout)
        elapsed = time.monotonic_ns() - start
        if result.returncode or result.stdout != expected:
            raise RuntimeError((str(exe), result.returncode, result.stderr[-500:]))
        return elapsed

    paths = dict(stock=stock, candidate=folder)
    for d in paths.values():
        sample(d)
    order = [("stock", "candidate"), ("candidate", "stock")] * 5
    rng.shuffle(order)
    pairs = [{name: sample(paths[name]) for name in pair} for pair in order]
    ratios = [r["candidate"] / r["stock"] for r in pairs]
    boot = sorted(median(rng.choices(ratios, k=len(ratios))) for _ in range(10000))
    return dict(
        seed=seed,
        order=order,
        process_ns=pairs,
        ratio=median(ratios),
        ci95=[boot[249], boot[9749]],
        prd_limit=1.05,
        within_limit=boot[9749] <= 1.05,
    )
