"""Offline smoke and mutation checks. Pass a graph-activity results.json file."""

from copy import deepcopy
from itertools import combinations
import json
from pathlib import Path
import sys

from schedule import CPU, GPU, LEX, Timeline, check, report


def reject(group, reason):
    try:
        report([group])
    except ValueError as error:
        check(reason in str(error), ("wrong failure", reason, str(error)))
        return
    raise AssertionError(f"mutation survived {reason}")


def overlap(group):
    # Reassign an actual interval to a concurrent slot, keeping thread
    # identity consistent to test the resource constraint itself.
    events = [e for t in group[GPU]["targets"] for e in t["physical"].values()]
    for a, b in combinations(events, 2):
        if max(int(e["begin"]) for e in (a, b)) < min(
            int(e["complete"]) for e in (a, b)
        ):
            a.update(slot=b["slot"], tid=b["tid"])
            reject(group, "overlap")
            return
    raise AssertionError("this fixture contains no concurrent service")


def exercise(path):
    data = json.loads(path.read_bytes())
    for phase, width in (("cold", 1), ("cold", 8), ("warm", 1), ("warm", 8)):
        if phase == "cold" and "cold-1" not in data:
            continue
        groups = [
            {k: g[k] for k in ("stock", CPU, GPU)} for g in data[f"{phase}-{width}"]
        ]
        result = report(groups)
        for group, pair in zip(groups, result["pairs"], strict=True):
            check(
                pair["budget_ns"]["matched_cpu_win"]
                == group[CPU]["through_cargo_ns"] - 1,
                pair["label"],
            )
            for key, mode in [("cpu", CPU), ("gpu", GPU)]:
                plan = pair[key]
                sample = group[mode]
                check(
                    sum(row[2] for row in plan["critical_path"])
                    == sample["through_cargo_ns"],
                    key,
                )
                clock = sample if width == 8 else sample["targets"][0]
                gate = (
                    sample["preparation_start_ns"]
                    if phase == "cold" and width == 8
                    else clock["start_ns"]
                )
                check(
                    plan["savings_ns"]["startup"] == gate - clock["charge_start_ns"]
                    and plan["remaining_ns"]["all_requests"]
                    <= plan["remaining_ns"]["all_services"]
                    < plan["wall_ns"],
                    key,
                )
                if width == 8:
                    # slots_used in the legacy report excludes lexer requests.
                    slots = {
                        int(e["slot"])
                        for t in sample["targets"]
                        for e in t["physical"].values()
                    }
                    check(len(plan["slot_predecessors"]) == 32 - len(slots), key)
    crossed = deepcopy(groups[0])
    a, b = crossed[GPU]["targets"][:2]
    a["physical"][LEX], b["physical"][LEX] = b["physical"][LEX], a["physical"][LEX]
    reject(crossed, "physical request")
    malformed = deepcopy(groups[0])
    t = malformed[GPU]["targets"][0]
    t["units"][LEX]["published_ns"] = t["units"]["compiler"]["begin_ns"] + 1
    reject(malformed, "overlap")
    # Break only the one-job order between the independent input and
    # either its immediately preceding or following unit.
    serial = deepcopy(groups[0])
    units = serial[GPU]["targets"][0]["units"]
    order = sorted(units, key=lambda k: units[k]["begin_ns"])
    i = max(0, order.index("bench_input") - 1)
    units[order[i]]["published_ns"] = units[order[i + 1]]["begin_ns"] + 1
    reject(serial, "overlap")
    missing = deepcopy(groups[0])
    del missing[GPU]["targets"][0]["units"]["bench_input"]
    reject(missing, "client clock")
    changed = deepcopy(groups[0])
    changed["stock"]["targets"][0]["units"]["bench_input"]["sources"] = {
        "lib.rs": "changed"
    }
    reject(changed, "different inputs")
    wrong = deepcopy(groups[0])
    wrong[GPU]["through_cargo_ns"] += 1
    reject(wrong, "wall")
    overlap(deepcopy(groups[0]))
    print(path, "replayed and rejected seven mutations")


def test_slot_release():
    # A and B share one slot. B waits from 5 to 8, then service lasts 4.
    # An independent C ends at 6. With instant service, C dominates.
    g = Timeline(0)
    g.add("a", "unit_service", 8, "start")
    g.add("b_sent", "prepare", 5, "start")
    g.add("b_accepted", "queue_gap", 8, "b_sent", "a")
    g.add("b", "unit_service", 12, "b_accepted")
    g.add("c", "host", 6, "start")
    g.add("cargo_exit", "join", 12, "b", "c")
    plan = g.analyze(12)
    check(
        plan["remaining_ns"]["unit_service"] == 6
        and plan["remaining_ns"]["prepare"] == 12,
        plan,
    )


if __name__ == "__main__":
    test_slot_release()
    check(len(sys.argv) > 1, "provide at least one results.json")
    for path in sys.argv[1:]:
        exercise(Path(path))
