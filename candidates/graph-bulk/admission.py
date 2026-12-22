"""Verify the frozen experimental decisions and backing Hyp assets before timing."""

import hashlib
from pathlib import Path
import re
import subprocess

BASE = Path(__file__).resolve().parents[2]
LEDGER = "4affb142e0ced26d388ec43546aa96afde65c27f"
# The asset checks include failed attempts cited in each assessment.
EXPECTED = {
    176: ("a88db7e6", "falsified", "9437158d"),
    177: ("2e4f6f9f", "supported", "8f960813"),
    178: ("0c87868c", "falsified", "cb605b18"),
    179: ("f8e450e6", "supported", "11184302"),
    180: ("5c7d5908", "supported", "05c21fc9"),
}
DECISIONS = {
    176: "Reject grouped waits. Keep independent slots as the GPU scheduling control.",
    177: "Select one warp per owner on independent streams.",
    178: "Exclude raw-source lexer. Only 11/74 owners emitted, first rejection TokenKind Clone at lib.rs byte 265.",
    179: "Fuse projection and metadata sessions on CPU and CUDA.",
    180: "Exclude scalar specialization. 31 extra instances, 14 parameter discrepancies and failed program quality.",
}


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def field(header, name):
    values = re.findall(r"^" + name + r": (.+)$", header, re.M)
    check(len(values) == 1, (name, values))
    return values[0]


def verify():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=BASE)

    def record(directory, identity):
        (path,) = (BASE / "hyp" / directory).glob(identity + "*.md")
        raw = path.read_bytes()
        check(
            raw == git("show", LEDGER + ":" + str(path.relative_to(BASE))),
            ("changed assessment chain", path),
        )
        header = raw.decode().split("---", 2)[1]
        check(
            field(header, "id") == path.stem and field(header, "archived") == "false",
            path,
        )
        return header

    assessments = list((BASE / "hyp/assessments").glob("A-*.md"))
    result = {}
    used = set()
    for task, (short, judgment, primary) in EXPECTED.items():
        h = record("hypotheses", "H-" + short)
        hid = field(h, "id")
        check(field(h, "scope").startswith(f"TASK-{task} "), hid)
        (path,) = [p for p in assessments if f"\nhypothesis: {hid}\n" in p.read_text()]
        a = record("assessments", path.stem)
        check(field(a, "judgment") == judgment, path)
        ids = re.findall(r"^- (E-[a-f0-9-]+)$", a, re.M)
        check(any(k.startswith("E-" + primary + "-") for k in ids), path)
        assets = {}
        for key in ids:
            check(key not in used, key)
            used.add(key)
            e = record("evidence", key)
            assets[key] = {}
            for data in re.findall(r"^- (D-[a-f0-9-]+)$", e, re.M):
                d = record("data", data)
                digest = field(d, "sha256")
                asset = BASE / "hyp/assets" / digest
                with asset.open("rb") as stream:
                    check(
                        asset.stat().st_size == int(field(d, "size"))
                        and hashlib.file_digest(stream, "sha256").hexdigest() == digest,
                        data,
                    )
                assets[key][data] = digest
            check(assets[key], key)
        result[str(task)] = dict(
            hypothesis=hid,
            assessment=path.stem,
            judgment=judgment,
            decision=DECISIONS[task],
            assets=assets,
        )
    check(set(result) == {str(i) for i in range(176, 181)}, "five decisions required")
    return result


if __name__ == "__main__":
    print("verified prior outcomes", list(verify()))
