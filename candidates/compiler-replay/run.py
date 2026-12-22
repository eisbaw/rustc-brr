"""Measure the same installed tools across fresh targets and successive Cargo edits."""

import argparse
import os
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--clean", action="store_true", help="require a restored clean checkout"
    )
    args = parser.parse_args()
    identity = None
    if args.clean:
        sys.path.insert(0, str(HERE.parent / "lexer-replay"))
        checkout = runpy.run_path(str(HERE.parent / "lexer-replay/run.py"))["checkout"]
        identity = checkout()
    sys.path.insert(0, str(HERE.parent / "compiler-program"))
    p = SimpleNamespace(**runpy.run_path(str(HERE.parent / "compiler-program/run.py")))
    from edits import edited

    root, report = p.setup()
    report.update(checkout=identity, affinity=sorted(os.sched_getaffinity(0)))
    # Isolate edit failures from the empty-target timing series.
    variants = [v for v in p.VARIANTS.values() if v[2] == "native"]
    with p.session(root, report, "incremental", variants) as state:
        edited(root, report, p, state)
    p.write(root / "edits.json", report)
    report["traces"] = {
        policy: p.profile(root, report, policy) for policy in p.POLICIES
    }
    p.screen(root, report)
    with p.session(root, report, "persistent", list(p.VARIANTS.values())) as steady:
        p.screen(root, report, steady)
    for policy in p.POLICIES:
        samples = [report["traces"][policy]["row"]]
        for group in report["cold"] + report["steady"]:
            samples.extend(group[f"{policy}-{d}-native"] for d in p.DEVICES)
        for key in ("binary", "text"):
            p.require(len({r[key] for r in samples}) == 1, (policy, key))
        for section, keys in (
            ("receipt", ("object", "packet", "archive")),
            ("physical", ("request", "object")),
        ):
            for key in keys:
                p.require(len({r[section][key] for r in samples}) == 1, (policy, key))
    inputs = p.control.inputs()
    first = p.read(root / "identity.json")
    p.require(all(first[k] == v for k, v in inputs.items()), "compiler inputs changed")
    if args.clean:
        p.require(checkout() == identity, "checkout changed")
    p.write(root / "results.json", report)


if __name__ == "__main__":
    main()
