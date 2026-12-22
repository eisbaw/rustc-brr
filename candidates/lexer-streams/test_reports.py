"""Replay a retained source compiler probe without running the compiler again."""

from itertools import permutations
from pathlib import Path
import sys
import experiment as streams


def reject(fn, *args):
    try:
        fn(*args)
    except RuntimeError:
        return
    raise AssertionError("invalid reports accepted")


def replay(root):
    original, edit = [
        (root / mode / "calls.out").read_text().splitlines()
        for mode in ("original", "edit")
    ]
    baseline = streams.reports(original)
    changed = streams.reports(edit)
    expected = streams.fixture_changes(baseline, changed)
    assert expected[0] == {"punctuation", "numbers"}
    assert expected[1]["source_delta"]["tokens"] == sum(changed["source"]) - sum(
        baseline["source"]
    )
    for order in permutations(edit):
        assert streams.fixture_changes(baseline, streams.reports(order)) == expected
    for i in range(len(original)):
        reject(streams.reports, original[:i] + original[i + 1 :])
        reject(
            streams.reports,
            original[:i] + [original[(i + 1) % len(original)]] + original[i + 1 :],
        )
    for name in ("numbers", "punctuation"):
        reject(streams.fixture_changes, baseline, {**changed, name: baseline[name]})
    reject(
        streams.fixture_changes, baseline, {**changed, "comments": baseline["numbers"]}
    )
    print(root, expected[0], expected[1]["source_delta"]["tokens"])


if __name__ == "__main__":
    if not sys.argv[1:]:
        raise SystemExit("pass the retained run directories")
    for arg in sys.argv[1:]:
        replay(Path(arg))
