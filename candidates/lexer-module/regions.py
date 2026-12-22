"""Diagnostic solver inputs have no inferred region values. Compare only after solving."""
from collections import Counter
import re
import struct
from inputs import invoke, require, sha, write


def points(s):
    return {(int(b), i) for b, lo, hi in re.findall(r'bb(\d+)\[(\d+)(?:\.\.=(\d+))?\]', s)
            for i in range(int(lo), int(hi or lo)+1)}


def table(path):
    text = path.read_text()
    seeds = {int(r): points(p) for r, p in re.findall(r"^\| '\?(\d+) live at \{(.*)\}", text, re.M)}
    edges = sorted({(int(x), int(y)) for x, y in re.findall(r"^\| '\?(\d+): '\?(\d+) due", text, re.M)})
    loans = [(int(bw), int(bb), int(i), int(r)) for bw, bb, i, r in re.findall(
        r"^\| bw(\d+): issued at bb(\d+)\[(\d+)\] in '\?(\d+)", text, re.M)]
    owner = path.name.split(".")[1]
    expected = {int(r): points(p) for r, p in re.findall(r"^\| '\?(\d+) \| U0 \| \{(.*)\}", text, re.M)}
    count = 1 + max({*seeds, *(i for pair in edges for i in pair), *(r for *_, r in loans)})
    require(set(expected) == set(range(count)), (owner, count, len(expected)))
    universe = sorted(set.union(*seeds.values()))
    require(universe, owner)
    index = {loc: j for j, loc in enumerate(universe)}
    width = (len(index) + 31) // 32

    def pack(rows):
        bits = [0]*(width*count)
        for r, locations in rows.items():
            for loc in locations:
                j = index[loc]
                bits[(j//32)*count + r] |= 1 << (j % 32)
        return bits

    facts = (path.parents[1] / 'facts' / owner / 'loan_issued_at.facts').read_text().splitlines()
    issued = []
    for line in facts:
        m = re.fullmatch(r'''"'\?(\d+)"\s+"bw(\d+)"\s+"Mid\(bb(\d+)\[(\d+)\]\)"''', line)
        require(m, line)
        r, bw, bb, i = map(int, m.groups())
        issued.append((bw, bb, i, r))
    require(sorted(issued) == sorted(loans), (owner, issued, loans))
    totals = Counter(owners=1, regions=count, edges=len(edges), loans=len(loans),
                     region_points=sum(map(len, expected.values())),
                     loan_region_points=sum(len(expected[r]) for _, _, _, r in loans))
    return owner, totals, width, edges, pack(seeds), pack(expected), loans


def compare(bin_dir, d, required):
    paths = sorted((d / "nll").glob("*.nll.0.mir"))
    require(len(paths) == 73, len(paths))
    counts, details = Counter(), {}
    header, arcs, live, oracle = [len(paths)], [], [], []
    for path in paths:
        name, summary, width, edges, seeds, expected, loans = table(path)
        header.extend([summary["regions"], width, len(edges), len(live), 1+5*len(paths)+len(arcs)])
        arcs.extend(i for pair in edges for i in pair)
        live.extend(seeds)
        oracle.extend(expected)
        counts.update(summary)
        details[name] = dict(summary=summary, loans=loans)
    require(set(details) == required, set(details) ^ required)
    data = header + arcs + live
    seed = d / "seeds.bin"
    seed.write_bytes(struct.pack(f"<{len(data)}I", *data))
    solution = struct.pack(f"<{len(oracle)}I", *oracle)
    for mode in ("cpu", "gpu"):
        out = d / (mode + ".regions")
        invoke(d, mode + "-regions", [bin_dir / mode, seed, out])
        require(out.read_bytes() == solution, (mode, "solved point set mismatch"))
    write(d / "loans.json", details)
    return dict(counts=counts, seed=sha(seed.read_bytes()), solved=sha(solution))
