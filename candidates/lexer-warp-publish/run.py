"""Pair projected MIR publication schedules on identical, freshly captured inputs."""

import json
import os
from pathlib import Path
import runpy
from statistics import median

HERE = Path(__file__).resolve().parent
suite = runpy.run_path(str(HERE.parent / "lexer-publish/run.py"))
test = suite["test"]
lib = test["lib"]
from inputs import invoke, require, sha, write  # noqa: E402


def load(path):
    return json.loads(path.read_text())


def sample(folder, binary, policy, source, expected, tag):
    obj = folder / (tag + ".o")
    args = ["--typed"] if policy == "typed" else []
    invoke(folder, tag, [binary, *args, source, obj, "13"])
    row = load(folder / (tag + ".out"))
    require(
        row["error"] == 0
        and len(row["samples_us"]) == row["verified_repeats"] == 13
        and row["upload_bytes"] == source.stat().st_size
        and row["output_bytes"] == len(expected)
        and obj.read_bytes() == expected,
        tag,
    )
    return median(row["samples_us"][1:])


def check_geometry(policy, control, candidate):
    sizes = {"runtimeLocals": (1, 32), "runtimeAttributes": (32, 128)}
    if policy == "resolved":
        sizes.update(inferOwners=(1, 32), publishAdjustments=(1, 32))
    for i, row in enumerate((control, candidate)):
        require(row["verified_repeats"] == len(row["samples_us"]) == 12, policy)
        dims = {k[0]: k[1:3] for k in row["trace"]["kernels"]}
        for name, lanes in sizes.items():
            require(list(dims[name]) == [74, lanes[i]], (name, dims[name]))
    for key in ("sha", "terminal_bytes", "arena_bytes", "upload_bytes"):
        require(control[key] == candidate[key], key)


def compare(root, prior, case, policy, kernels, candidate):
    src = root / case / policy
    folder = prior / case / policy
    folder.mkdir(parents=True)
    packet = folder / "input.qin"
    packet.hardlink_to(src / "input.qin")
    digest = sha(packet.read_bytes())
    bad = case == "mutable"
    control = lib["compile_one"](
        prior, folder, policy, "gpu", invalid=bad, extra_kernels=kernels
    )
    if bad:
        require(control["error"] == candidate["error"] == 499, case)
        require(
            all(control[k] == candidate[k] for k in ("at", "owner", "output_bytes")),
            policy,
        )
        return dict(error=499, input=digest)

    check_geometry(policy, control, candidate)
    expected = (src / "cpu.o").read_bytes()
    require(
        (folder / "gpu.o").read_bytes() == (src / "gpu.o").read_bytes() == expected, src
    )
    binaries = {"prior": prior / "shared/gpu", "warp": root / "shared/gpu"}
    pairs = []
    for i in range(6):
        order = list(binaries)
        if i % 2:
            order.reverse()
        pairs.append(
            {
                key: sample(
                    folder, binaries[key], policy, packet, expected, f"{key}-{i}"
                )
                for key in order
            }
        )
    require(sha(packet.read_bytes()) == digest, packet)
    ratio = median(p["warp"] / p["prior"] for p in pairs)
    us = {k: median(p[k] for p in pairs) for k in binaries}
    print(case, policy, us, "paired ratio", ratio, flush=True)
    return dict(input=digest, prior=control, pairs_us=pairs, median_us=us, ratio=ratio)


def main():
    root = suite["main"](HERE)
    report = load(root / "results.json")
    prior = root / "prior"
    shared = prior / "shared"
    shared.mkdir(parents=True)
    workers = lib["lower"].compile_workers(shared, HERE / "prior.cu")
    identity = load(root / "identity.json")
    for path, record in ((shared, workers), (root / "shared", identity["workers"])):
        require(sha((path / "gpu").read_bytes()) == record["gpu"]["sha256"], path)
    kernels = list(test["runtime"]["KERNELS"])
    kernels.insert(kernels.index("runtimeLayout"), "runtimeAttributes")
    kernels.insert(kernels.index("runtimeBlocks"), "runtimeInline")
    before = os.sched_getaffinity(0)
    try:
        os.sched_setaffinity(0, {6})
        comparison = dict(control_workers=workers, core=sorted(os.sched_getaffinity(0)))
        for case in (*test["CASES"], "mutable"):
            comparison[case] = {}
            for policy in test["POLICIES"]:
                candidate = report[case][policy]["workers"]["gpu"]
                comparison[case][policy] = compare(
                    root, prior, case, policy, kernels, candidate
                )
                write(root / "pairs.json", comparison)
    finally:
        os.sched_setaffinity(0, before)
    print(root / "pairs.json")


if __name__ == "__main__":
    main()
