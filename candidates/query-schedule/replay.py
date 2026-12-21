"""Model zero-cost joint replacement and the remaining time budget for 2×."""

from collections import defaultdict
import json

import segmentation
from schedule_model import LABEL, marginal, report, require

BODY = {"typeck_root", "mir_borrowck", "mir_built"}
MIDDLE = {"mir_built", "mir_prepare", "mir_check", "borrow"}


def replay(folder, selected):
    measured = json.loads((folder / "timeline.json").read_text())
    epoch = measured["cargo_start_ns"] // 1000
    units = measured["units"]
    events = defaultdict(list)
    for r in json.loads((folder / "chrome_profiler.json").read_text()):
        if r["ph"] == "X":
            start = r["ts"] - epoch
            events[r["pid"]].append((start, start + r["dur"], r["name"]))
    spans = {k: {} for k in ("resolved", "typed", "backend", "resolved_host_metadata")}
    ranking = []
    for u in units:
        if u["kind"] == "run":
            continue
        lo = round(u["start"] * 1e6)
        hi = lo + round(u["duration"] * 1e6)
        local = events[u["pid"]]
        cuts = {}
        for label in ("required_analysis", "MIR_checking", "coherence_checking"):
            cuts[label] = min((a for a, b, name in local if name == label), default=hi)
        prepare = cuts["required_analysis"]
        typed = cuts["MIR_checking"]
        early = {k: {query: sum(name == query and a < cut for a, b, name in local)
                     for query in BODY} for k, cut in cuts.items()}
        for k, table in spans.items():
            cut = typed if k == "typed" else prepare
            stages = report.ELIGIBLE.copy()
            if k != "backend":
                stages |= MIDDLE
            if k in ("resolved", "typed"):
                stages.add("metadata")
            # Leave expansion, resolution, lints, linking and unclassified work charged.
            table[u["i"]] = sorted(
                (max(lo, a), min(hi, b)) for a, b, name in local
                if lo < b and a < hi and a >= cut
                and (LABEL.get(name) in stages or (k.startswith("resolved") and name == "required_analysis"))
            )
        ranking.append(dict(crate=u["crate"], i=u["i"], cut_us=cuts, forced=early,
                            covered_us={k: segmentation.union(table[u["i"]]) for k, table in spans.items()},
                            saved_us=marginal(units, {u["i"]}, spans["resolved"])))
    ids = set(spans["resolved"])
    chosen, = [u["i"] for u in units if u["crate"] == selected]
    wall = measured["wall_us"]
    estimates = {}
    for scope, targets in (("single", {chosen}), ("broad", ids)):
        estimates[scope] = {}
        for cut, table in spans.items():
            saved = marginal(units, targets, table)
            require(0 <= saved <= measured["all_compilers_us"] < wall, "invalid schedule")
            estimates[scope][cut] = dict(saved_us=saved, ceiling=wall/(wall-saved),
                                          slack_to_2x_us=saved-wall/2)
    return dict(wall_us=wall, partition_us=measured["partition_us"],
                estimates=estimates, ranking=sorted(ranking, key=lambda x: -x["saved_us"]))
