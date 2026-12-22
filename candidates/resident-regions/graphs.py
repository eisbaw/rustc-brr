"""Pack lowered constraints separately from stock NLL region values.

Only the trusted pinned compiler's diagnostic format is supported. Input
includes rustc's placeholder lowering and liveness, never its SCCs.
"""

import array
import re
from collections import Counter

CRATES = ("rustc_lexer", "itertools", "serde_core")
POINT = re.compile(r"bb(\d+)\[(\d+)(?:\.\.=(\d+))?\]")
NAME = re.compile(r"!([0-9]+)_([0-9]+)(?:\.Named\(DefId\([^()]+\)\))?")


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def ranges(text, bounds):
    if not text:
        return
    for part in text.split(", "):
        m = POINT.fullmatch(part)
        require(m, part)
        b, lo, hi = m.groups()
        start, stop = bounds[int(b)]
        x, y = start + int(lo), start + int(hi or lo)
        require(start <= x <= y < stop, part)
        yield x, y


def inputs(free, constraints, dot):
    # Raw node labels distinguish placeholders from existential variables.
    nodes = re.findall(r'^    r(\d+)\[label="(.+)"\]\[shape="box"\];$', dot, re.M)
    n = len(nodes)
    require(0 < n <= 1024 and n == dot.count("[shape="), n)
    free_rows = re.findall(
        r"^\| '\?(\d+) \| (?:Local|External|Global) \| \[(.*)\]$", free, re.M
    )
    nf = len(free_rows)
    require(0 < nf <= min(n, 32) and free.count(" | [") == nf, free)
    allowed = []
    for i, (r, row) in enumerate(free_rows):
        ends = [int(x[2:]) for x in row.split(", ")]
        require(
            int(r) == i
            and i in ends
            and len(set(ends)) == len(ends)
            and max(ends) < nf,
            row,
        )
        allowed.append(sum(1 << x for x in ends))
    placeholders = {}
    counts = Counter()
    for i, (r, name) in enumerate(nodes):
        require(int(r) == i, name)
        if "(for<" in name:
            u = int(re.search(r"/U(\d+)", name)[1])
            placeholders[u, counts[u]] = i
            counts[u] += 1
    # In this pinned dump each placeholder is named by universe and
    # allocation ordinal. Check the mapping against every output bit.
    first = nf + len(placeholders)
    live = re.findall(r"^\| '\?(\d+) live at \{(.*)\}$", constraints, re.M)
    require(
        len(live) == constraints.count(" live at ") and live[0][0] == "0", "liveness"
    )
    bounds = []
    size = first
    for part in live[0][1].split(", "):
        b, x, y = POINT.fullmatch(part).groups()
        require(int(b) == len(bounds) and x == "0", part)
        end = size + 1 + int(y or x)
        bounds.append((size, end))
        size = end
    require(size < 65536, size)
    # A range inclusive of both endpoints fits in one word.
    seeds = []

    def seed(r, lo, hi):
        require(r < n and lo <= hi < size, (r, lo, hi))
        seeds.extend((r, lo | (hi << 16)))

    for i, r in enumerate(placeholders.values()):
        seed(r, nf + i, nf + i)
    for r, points in live:
        lo, hi = -1, -1
        for a, b in ranges(points, bounds):
            if a != hi + 1:
                if lo >= 0:
                    seed(int(r), lo, hi)
                lo = a
            hi = b
        seed(int(r), lo, hi)
    edges = re.findall(r"^\| '\?(\d+): '\?(\d+) due to ", constraints, re.M)
    require(len(edges) == constraints.count(" due to "), "constraints")
    graph = [[] for _ in range(n)]
    for a, b in edges:
        require(max(int(a), int(b)) < n, (a, b))
        graph[int(a)].append(int(b))
    index = [0]
    for row in graph:
        index.append(index[-1] + len(row))
    values = [
        n,
        nf,
        size,
        len(seeds) // 2,
        *allowed,
        *seeds,
        *index,
        *(j for row in graph for j in row),
    ]
    return values, bounds, placeholders


def oracle(text, values, bounds, placeholders):
    n, nf, size = values[:3]
    stride = (size + 31) // 32
    names = {key: nf + i for i, key in enumerate(placeholders)}
    result = bytearray()
    residual = []
    rows = re.findall(r"^\| '\?(\d+) \| U\d+ \| \{(.*)\}$", text, re.M)
    require(len(rows) == n, (n, len(rows)))
    for i, (r, items) in enumerate(rows):
        require(int(r) == i, r)
        bits = 0
        for item in items.split(", ") if items else ():
            if item.startswith("'?"):
                bit = int(item[2:])
                require(0 <= bit < nf, item)
                bits |= 1 << bit
            elif item.startswith("!"):
                require(NAME.fullmatch(item), item)
                key = tuple(map(int, NAME.fullmatch(item).groups()))
                bits |= 1 << names[key]
            else:
                (span,) = ranges(item, bounds)
                a, b = span
                bits |= ((1 << (b - a + 1)) - 1) << a
        result.extend(bits.to_bytes(stride * 4, "little"))
        if i < nf:
            residual.append(bits & ((1 << nf) - 1) & ~values[4 + i])
    return result, residual


def pack(root, crates=CRATES):
    # Separate job table and data. A job spans one word column of one
    # body's region matrix. Larger matrices use more independent blocks.
    raw = array.array("I")
    jobs = []
    expected = bytearray()
    residual = array.array("I")
    bodies = {}
    for name in crates:
        folder = root / name
        files = sorted(folder.glob("*.mir"))
        require(
            files and len(files) == len(list(folder.glob("*.regioncx.all.dot"))), name
        )
        for path in files:
            free, tail = path.read_text().split("| Inferred Region Values\n")
            solved, constraints = tail.split("| Inference Constraints\n")
            constraints = constraints.split("\n\n", 1)[0].split("| Borrows", 1)[0]
            dot = path.with_suffix(".regioncx.all.dot").read_text()
            data, bounds, ph = inputs(free, constraints, dot)
            n, nf, size, seeds = data[:4]
            stride = (size + 31) // 32
            jobs.extend((len(raw), i) for i in range(stride))
            raw.extend((len(expected) // 4, len(residual), *data))
            out, miss = oracle(solved, data, bounds, ph)
            expected.extend(out)
            residual.extend(miss)
            bodies[path.name] = dict(
                regions=n,
                points=size - nf - len(ph),
                free=nf,
                placeholders=len(ph),
                edges=len(data) - 4 - nf - 2 * seeds - n - 1,
                obligations=sum(x.bit_count() for x in miss),
            )
    head = array.array("I", [len(jobs), len(expected) // 4, len(residual)])
    for job in jobs:
        head.extend(job)
    return (head + raw).tobytes(), residual.tobytes() + expected, bodies
