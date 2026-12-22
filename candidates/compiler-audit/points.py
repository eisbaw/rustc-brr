"""Audit the location archive against stock NLL and independent corruptions."""

from contextlib import redirect_stdout
from dataclasses import replace
import json
from pathlib import Path
import struct
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lexer-places"))
import mapping
import events
from inputs import require, sha


def audit(root, out):
    expected = json.loads((root / "aligned.json").read_bytes())
    with redirect_stdout(sys.stderr):
        mapping.check(root, output=out / "aligned.json")
    actual = json.loads((out / "aligned.json").read_bytes())
    require(actual == expected, "location replay differs from record")
    d = root / "original"
    tables = d / "typed/gpu.o.lpl"
    raw = bytearray(tables.read_bytes())
    _, nb, ne, nl = struct.unpack_from("<4I", raw)
    require(nl > 0, "empty loan table")
    # Keep the loan count and all event locations intact but exceed the
    # native two-word temporary mask. Reject before shifting a bit.
    struct.pack_into("<I", raw, 32 + 64 * nb + 256 * ne + 8, 64)
    invalid = out / "bounds.lpl"
    invalid.write_bytes(raw)
    try:
        events.table(invalid)
    except RuntimeError as err:
        require("bit=64" in str(err), err)
    else:
        raise ValueError("unrepresentable loan accepted")

    # Exchange two legal masks of equal cardinality at real call sites.
    # Only the independent rustc state can determine which loan belongs there.
    q = mapping.Image(d / "typed/input.qin")
    refs = mapping.origins.stock.thir(d, q)
    for owner, body in events.table(tables).items():
        if len(body[2]) < 2:
            continue
        frame = mapping.origins.Frame(d, q, refs[owner], body)
        proof, _ = frame.identities()
        values, misses = frame.checkpoints(proof)
        require(not misses, frame.name)
        for i in frame.sites:
            for j in frame.sites:
                if values[i] == values[j] or len(values[i]) != len(values[j]):
                    continue
                a, b = frame.es[i], frame.es[j]
                frame.es[i] = replace(a, active=b.active)
                frame.es[j] = replace(b, active=a.active)
                _, bad = frame.checkpoints(proof)
                require({r[2] for r in bad if r[0] == "call"} == {i, j}, bad)
                return dict(
                    archive=sha((root / "aligned.json").read_bytes()),
                    cases=len(actual),
                    totals=actual["original"]["totals"],
                    rejected=dict(bit=64, owner=owner, exchanged=bad),
                )
    raise ValueError("no distinguishable loans")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as out:
        print(json.dumps(audit(Path(sys.argv[1]), Path(out)), indent=2))
