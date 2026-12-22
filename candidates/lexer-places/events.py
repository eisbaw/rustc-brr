"""Decode a device event table and reject stale identities and malformed edges."""

from collections import namedtuple
from dataclasses import dataclass
import struct
from inputs import require
from verify import Op, NONE

Body = namedtuple(
    "Body",
    "owner parent root item value params const entry ret cleanup error site event_first event_count loan_first loan_count",
)
Loan = namedtuple(
    "Loan",
    "owner stored bit pc site start last cause base mode binding root ancestors slot guard flags",
)
Projection = namedtuple("Projection", "kind site index aux")
OP = "Unused Call Branch Return Jump Resume Unreachable Input Literal Constant Copy Move Place Field Borrow Deref Aggregate Closure Upvar Unary Binary Cast Assign AssignOp Join Unit Bind PatternPlace TestVariant TestLiteral TestRange ScopeEnd Coerce Never Declare String IndexResult".split()


@dataclass(frozen=True)
class Event:
    pc: int
    x: Op
    active: tuple
    kind: int
    base: int
    guard: int
    test: int
    path: tuple
    parent: int
    block: int
    binding: int
    source: int
    flags: int
    arm: int
    pattern: int

    @property
    def edges(self):
        return tuple(v for v in (self.x.next, self.x.other, self.x.unwind) if v)


def decode(row):
    x = Op(*row[1:17])
    count = row[24]
    require(count <= 8 and not any(row[25 + 4 * count : 57]), row)
    path = tuple(Projection(*row[i : i + 4]) for i in range(25, 25 + 4 * count, 4))
    return Event(
        row[0], x, (row[18] | row[19] << 32, row[17]), *row[20:24], path, *row[57:]
    )


def table(file):
    raw = file.read_bytes()
    magic, nb, ne, nl, bw, ew, lw, none = struct.unpack_from("<8I", raw)
    require(
        (magic, bw, ew, lw, none) == (0x314C504C, 16, 64, 16, NONE)
        and len(raw) == 32 + 64 * (nb + 4 * ne + nl),
        file,
    )

    def rows(start, width, n):
        return struct.iter_unpack(f"<{width}I", raw[start : start + 4 * width * n])

    bodies = [Body(*row) for row in rows(32, 16, nb)]
    events = [decode(row) for row in rows(32 + 64 * nb, 64, ne)]
    loans = [Loan(*row) for row in rows(32 + 64 * nb + 256 * ne, 16, nl)]
    out = {}
    used = set()
    n = m = 0
    for b in bodies:
        require((b.event_first, b.loan_first) == (n, m) and b.owner not in out, b)
        es = {e.pc: e for e in events[n : n + b.event_count]}
        ls = {(x.stored, x.bit): x for x in loans[m : m + b.loan_count]}
        n += b.event_count
        m += b.loan_count
        require(
            len(es) == b.event_count
            and len(ls) == b.loan_count
            and not used.intersection(es),
            b,
        )
        used.update(es)
        todo = [b.entry]
        seen = set()
        while todo:
            pc = todo.pop()
            if pc in seen:
                continue
            seen.add(pc)
            e = es[pc]
            require(
                e.x.body == b.owner
                and 0 < e.x.op < len(OP)
                and not (e.x.other and e.x.unwind),
                e,
            )
            todo.extend(e.edges)
        require(seen == es.keys(), (b, seen ^ es.keys()))
        for l in ls.values():
            require(
                l.owner == b.owner
                and l.stored in (0, 1)
                and l.bit < (32 if l.stored else 64)
                and l.cause <= 3
                and l.pc in es
                and l.start in es
                and (l.last in es or l.last == NONE),
                l,
            )
            x = es[l.pc].x
            require(
                x.op == (14, 17, 2, 2)[l.cause] and (l.cause >= 2 or x.site == l.site),
                l,
            )
        masks = [sum(1 << j for k, j in ls if k == s) for s in (0, 1)]
        for e in es.values():
            require(all(not (a & ~mask) for a, mask in zip(e.active, masks)), e)
        out[b.owner] = (b, es, ls)
    require((n, m) == (ne, nl), file)
    return out


def compare(a, b, policies=False):
    """Adjustment PCs and type indices belong to the input packet's arena."""
    require(a.keys() == b.keys(), "changed owner set")
    if not policies:
        for owner in a:
            require(a[owner] == b[owner], ("different schedules", owner))
        return
    for owner, (body, es, ls) in a.items():
        other, events, loans = b[owner]
        require(body == other and len(es) == len(events), owner)
        remap = {}
        pending = [(body.entry, other.entry)]
        while pending:
            i, j = pending.pop()
            if i in remap:
                require(remap[i] == j, (i, j))
                continue
            remap[i] = j
            l, r = es[i], events[j]
            require(len(l.edges) == len(r.edges), (l, r))
            pending.extend(zip(l.edges, r.edges))
        require(len(set(remap.values())) == len(es), owner)
        remap.update({0: 0, NONE: NONE})

        def mapped(loan):
            return loan._replace(
                pc=remap[loan.pc], start=remap[loan.start], last=remap[loan.last], bit=0
            )

        require(
            len(set(map(mapped, ls.values()))) == len(ls) == len(loans)
            and set(map(mapped, ls.values()))
            == {v._replace(bit=0) for v in loans.values()},
            owner,
        )
        for pc, e in es.items():
            r = events[remap[pc]]
            x = e.x._replace(
                ty=r.x.ty,
                first=r.x.first if e.x.op == 17 else e.x.first,
                next=remap[e.x.next],
                other=remap[e.x.other],
                unwind=remap[e.x.unwind],
            )
            require(
                x == r.x
                and (
                    e.kind,
                    e.base,
                    e.guard,
                    e.test,
                    e.path,
                    e.flags,
                    e.arm,
                    e.pattern,
                    e.parent,
                    e.block,
                    e.binding,
                    e.source,
                )
                == (
                    r.kind,
                    r.base,
                    r.guard,
                    r.test,
                    r.path,
                    r.flags,
                    r.arm,
                    r.pattern,
                    r.parent,
                    r.block,
                    r.binding,
                    r.source,
                ),
                (e, r),
            )
            require(
                {mapped(ls[k]) for k in active(e, ls)}
                == {loans[k]._replace(bit=0) for k in active(r, loans)},
                (e, r),
            )


def active(e, loans):
    return {k for k in loans if e.active[k[0]] >> k[1] & 1}
