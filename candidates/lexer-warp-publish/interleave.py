"""Repeat H-797251e0 with the frozen binaries and rotated input order."""

import itertools
import os
from pathlib import Path
import runpy
from statistics import median
import tempfile
import time

HERE = Path(__file__).resolve().parent
trial = runpy.run_path(str(HERE / "run.py"))
monitor = runpy.run_path(str(HERE.parent / "lexer-fused-publish/run.py"))["pressure"]
from inputs import control, require, sha, write  # noqa: E402

RUNS = control.ROOT / "runs"
BASE = RUNS / "lexer-warp-publish-4ww9yt3f"
PINS = {
    "identity.json": "57780047d2581b824f9370d6f31bc5c1f72e066c269ccfa888a0e4c85dc47aec",
    "pairs.json": "6f34afa8f32c25d5cf226cefd68882f017e402201a31b24fc79ae554dc3927e1",
    "results.json": "d4572fc359350673cf64e22aa4b764776f0642be735596d7b5068a500af7d892",
}


def main():
    root = Path(tempfile.mkdtemp(prefix="lexer-interleaved-", dir=RUNS))
    print(root, flush=True)
    for path, digest in PINS.items():
        require(sha((BASE / path).read_bytes()) == digest, path)
    load = trial["load"]
    previous = load(BASE / "pairs.json")
    results = load(BASE / "results.json")
    identity = load(BASE / "identity.json")
    binaries = {"prior": BASE / "prior/shared/gpu", "warp": BASE / "shared/gpu"}
    pins = {
        "prior": previous["control_workers"]["gpu"]["sha256"],
        "warp": identity["workers"]["gpu"]["sha256"],
    }
    inputs = {}
    for case, policy in itertools.product(
        ("original", "edited"), ("typed", "resolved")
    ):
        src = BASE / case / policy
        packet = src / "input.qin"
        expected = (src / "cpu.o").read_bytes()
        require(sha(packet.read_bytes()) == previous[case][policy]["input"], packet)
        require(sha(expected) == results[case][policy]["workers"]["cpu"]["sha"], src)
        inputs[case + "-" + policy] = (policy, packet, expected)
    os.sched_setaffinity(0, {6})
    report = dict(
        core=sorted(os.sched_getaffinity(0)),
        pins=PINS,
        binaries=pins,
        base=BASE,
        blocks=[],
    )
    labels = list(inputs)
    with monitor(root):
        for i in range(8):
            # Each input occupies each ordinal twice, with opposite arm order.
            shift = i // 2
            block = {}
            for j, label in enumerate(labels[shift:] + labels[:shift]):
                policy, packet, expected = inputs[label]
                folder = root / f"{i}-{j}-{label}"
                folder.mkdir()
                order = list(binaries)
                if i % 2:
                    order.reverse()
                pair = block[label] = {}
                for mode in order:
                    binary = binaries[mode]
                    require(sha(binary.read_bytes()) == pins[mode], binary)
                    start = time.time_ns()
                    elapsed = trial["sample"](
                        folder, binary, policy, packet, expected, mode
                    )
                    pair[mode] = dict(start=start, end=time.time_ns(), us=elapsed)
            report["blocks"].append(block)
            write(root / "partial.json", report)
            print(
                i,
                {
                    k: round(v["warp"]["us"] / v["prior"]["us"], 3)
                    for k, v in block.items()
                },
                flush=True,
            )
    summary = report["summary"] = {}
    for label in labels:
        pairs = [block[label] for block in report["blocks"]]
        summary[label] = dict(
            us={m: median(pair[m]["us"] for pair in pairs) for m in binaries},
            ratio=median(pair["warp"]["us"] / pair["prior"]["us"] for pair in pairs),
        )
    write(root / "results.json", report)
    print(summary, root / "results.json")


if __name__ == "__main__":
    main()
