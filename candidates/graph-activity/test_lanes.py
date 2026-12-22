"""Small destructive tests on in-memory copies of real diagnostic records."""

from collections import Counter
from pathlib import Path
import sys
import lanes
from replay_activity import read, verify, check, GPU


def exercise(root):
    key = f"8-{GPU}"
    trial = read(root / "results.json")["traces"][key]
    timeline = read(root / ("trace-" + key) / "timeline.json")
    jobs = list(trial["sample"]["lexer_jobs"].values())
    job = jobs[0]

    def data(j):
        return (root / "attempts" / f"lanes-{j['nonce']}.bin").read_bytes()

    raw = data(job)
    size = lanes.BLOCK.size
    ranges = {(r["nonce"], r["stage"]): r for r in timeline["ranges"]}

    def reject(buf, why):
        try:
            lanes.decode(
                buf,
                job,
                ranges,
                verify.grids.STAGES,
                {},
                {"mirrorSites": {"counts": Counter(), "longest": {}}},
            )
        except ValueError as exc:
            check(why in str(exc), exc)
            return
        raise AssertionError(why)

    reject(raw[:-size], "block length")
    reject(data(jobs[1]), "block identity")
    reject(raw[size : size * 2] + raw[:size] + raw[size * 2 :], "block identity")
    for pos, error in (
        (24, "block identity"),
        (48, "block identity"),
        (52, "block identity"),
        (56, "ballot"),
        (84, "ballot"),
    ):
        wrong = bytearray(raw)
        wrong[pos] ^= 1
        reject(wrong, error)
    reject(raw[:8] * 2 + raw[16:], "block clock")
    print("Rejected nine missing, crossed or damaged block witnesses")


if __name__ == "__main__":
    exercise(Path(sys.argv[1]))
