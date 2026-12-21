"""Compare the worker's terminal facts to independent stock diagnostics."""
from collections import Counter
import json
import re
import statistics

TYPES = {1: "bool", 2: "char", 3: "u32", 4: "u64"}
SCOPE = re.compile(
    r"Expr \{\s+ty: ([^\n]+)\s+temp_scope_id: [^\n]+\s+span: [^\n]+\s+"
    r"kind:\s+Scope \{\s+region_scope: [^\n]+\s+hir_id: HirId\(DefId\(0:(\d+) ~ [^\n]+?\)\.(\d+)\)"
)


# THIR Scope includes adjustments. The type seed pass precedes method
# selection. Compare the argument itself and count the unimplemented borrow.
AUTOREF = re.compile(
    r"\s+value:\s+Expr \{\s+ty: [^\n]+\s+temp_scope_id: [^\n]+\s+span: [^\n]+\s+"
    r"kind:\s+Borrow \(\s+borrow_kind: Shared\s+arg:\s+Expr \{\s+ty: ([^\n]+)"
)


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def types(folder, lines):
    cpu = (folder / "cpu.out").read_text()
    raw = re.findall(r"^type (\d+) (\d+) (\d+)$", lines, re.M)
    check(raw == re.findall(r"^type (\d+) (\d+) (\d+)$", cpu, re.M), "CPU/GPU inferred types")
    if folder.name in ("overlap", "mismatch", "explicit"):
        return {}
    thir = (folder / "thir.out").read_text()
    stock, adjustments = {}, set()
    for match in SCOPE.finditer(thir):
        ty, owner, local = match.groups()
        key = owner, local
        borrow = AUTOREF.match(thir, match.end())
        if borrow:
            adjustments.add(key)
            ty = borrow[1]
        stock[key] = ty
    check(stock, f"{folder}: missing stock THIR scopes")
    predicted = {(o, i): TYPES[int(t)] for o, i, t in raw}
    shared = stock.keys() & predicted.keys()
    check(shared, f"{folder}: no common inferred expressions")
    errors = sorted((k, predicted[k], stock[k]) for k in shared if predicted[k] != stock[k])
    check(not errors, f"{folder}: stock THIR disagrees {errors[:5]}")
    return dict(implicit_borrows_missing=len(shared & adjustments), inferred=len(raw), stock_scopes=len(stock), compared=len(shared),
                owners_compared=len({o for o, _ in shared}))


def borrow(folder, lines):
    json_errors = [json.loads(row) for row in (folder / "pristine.err").read_text().splitlines()]
    conflict, = [e for e in json_errors if (e.get("code") or {}).get("code") == "E0499"]
    primary, = [s for s in conflict["spans"] if s["is_primary"]]
    where = f"lo={primary['byte_start']} hi={primary['byte_end']}"
    check("error=9 " in lines and where in lines, f"borrow disagreement {where}, {lines}")


def substitutions(folder, lines):
    mir = (folder / "mir.out").read_text()
    actual = sorted(TYPES[int(t)] for t in re.findall(r"^substitution \d+ \d+ (\d+)", lines, re.M))
    stock = sorted(re.findall(r"inlined select::<(u\d+)>", mir))
    check(actual == stock == ["u32", "u64"], f"substitution mismatch {actual} vs {stock}")
    check("closures=1" in lines and "mix::{closure#0}" in mir, "missing closure family")
    check(mir.count("drop(_") == 2, "stock conditional drops")
    check(sum(" Drop " in line for line in lines.splitlines()) == 2, "candidate conditional drops")
    check(sum(" Borrow " in line for line in lines.splitlines()) == 2, "candidate loans")


def inspect(folder, *, check_types=True):
    lines = (folder / "gpu.out").read_text()
    rows = [line for line in lines.splitlines() if line.startswith("body ")]
    reasons = Counter(int(re.search(r"error=(\d+)", line)[1]) for line in rows if " Closure " not in line)
    stats = types(folder, lines) if check_types else {}
    stats.update(bodies=len(rows), errors=dict(reasons))
    if folder.name == "overlap":
        borrow(folder, lines)
    elif folder.name == "explicit":
        check("error=17 " in lines and "substitution " not in lines, "ignored explicit generic argument")
    elif folder.name == "mismatch":
        check("error=6 " in lines, "missing candidate type mismatch")
    elif folder.name == "scalar":
        substitutions(folder, lines)
    elif folder.name == "rustc_lexer":
        check(len(rows) == 74, "frozen lexer body count")
        for name in ["is_id_start", "is_id_continue", "is_whitespace", "is_ascii", "is_bytes", "in_single_quotes", "in_double_quotes", "EOF_CHAR"]:
            check(any(f"'{name}'" in line and "error=0 " in line for line in rows),
                  f"lost supported lexer function {name}")
    samples = re.findall(r"^root_ns (\d+) (\d+) (\d+)", lines, re.M)
    intervals = [(int(a), int(b)) for _, a, b in samples]
    stats["peak_roots"] = max(sum(c <= a < d for c, d in intervals) for a, _ in intervals)
    for schedule in ["cpu", "gpu"]:
        output = (folder / f"{schedule}.out").read_text()
        cold, *warm = map(float, re.findall(r"region_us ([\d.]+)", output))
        stats[schedule] = dict(cold_us=cold, warm_us=statistics.median(warm),
                               setup_us=float(re.search(r"setup_us ([\d.]+)", output)[1]))
    for run in ["pristine", "cut"]:
        stats[run + "_us"] = json.loads((folder / f"{run}.json").read_text())["wall_us"]
    if (folder / "object.json").exists():
        stats["stock_object_us"] = json.loads((folder / "object.json").read_text())["wall_us"]
    return stats
