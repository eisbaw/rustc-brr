"""Profile the original compiler independently of latency trials."""

from collections import Counter, defaultdict
import json
from statistics import geometric_mean

import profiles
from schedule_model import LABEL, marginal, report
from confirm import save, require, corpus, control

# Mono collection and lowering belong to rustc. Only the LLVM-labelled intervals
# are in the narrow cut. Cuts are overlapping counterfactuals, never additive.
LLVM = {"llvm", "object"}
SEMANTICS = {"frontend", "mir_built", "borrow", "mir_prepare", "mir_check", "metadata"}
TRAITS = {
    "coherence_checking",
    "compare_impl_item",
    "type_op_prove_predicate",
    "evaluate_root_goal_for_proof_tree_raw",
    "codegen_select_candidate",
    "try_normalize_generic_arg_after_erasing_regions",
}
QUERIES = {
    "type": {"typeck_root", "check_well_formed", "check_type_wf"},
    "trait": TRAITS,
    "type_or_trait": TRAITS | {"typeck_root", "check_well_formed", "check_type_wf"},
}
STAGES = {
    "llvm": LLVM,
    "backend": report.ELIGIBLE,
    "semantic": SEMANTICS,
    "semantic_backend": SEMANTICS | report.ELIGIBLE,
    **{stage: {stage} for stage in SEMANTICS | {"mono", "lower", "mir_opt", "link"}},
}


def union(spans):
    end = total = 0
    for a, b in sorted(spans):
        total += max(0, b - max(end, a))
        end = max(b, end)
    return total


def segment(root, name, measured, selected):
    units = measured["units"]
    events = defaultdict(list)
    epoch = measured["cargo_start_ns"] // 1000
    for r in json.loads((root / f"{name}-stock/chrome_profiler.json").read_text()):
        if r["ph"] == "X":
            start = r["ts"] - epoch
            events[r["pid"]].append((start, start + r["dur"], r["name"], r["cat"]))
    cuts = {k: {} for k in [*STAGES, *QUERIES]}
    busy = []
    for u in units:
        if u["kind"] == "run":
            continue
        lo = round(u["start"] * 1e6)
        hi = lo + round(u["duration"] * 1e6)
        busy += [(lo, 1), (hi, -1)]
        local = defaultdict(list)
        counts = Counter()
        for start, end, label, category in events[u["pid"]]:
            a, b = max(lo, start), min(hi, end)
            if a >= b:
                continue
            if category == "Query":
                counts[label] += 1
            local[label].append((a, b))
        u["queries"] = sorted(
            [dict(name=k, count=n, inclusive_union_us=union(local[k])) for k, n in counts.items()],
            key=lambda r: (-r["inclusive_union_us"], r["name"]),
        )[:20]
        for k, spans in cuts.items():
            spans[u["i"]] = sorted(
                span
                for label, items in local.items()
                if (label in QUERIES[k] if k in QUERIES else LABEL.get(label) in STAGES[k])
                for span in items
            )
        u["inclusive_union_us"] = {k: union(table[u["i"]]) for k, table in cuts.items()}

    ids = set(cuts["llvm"])
    chosen = {u["i"] for u in units if u["crate"] in selected}
    require(len(chosen) == len(selected), "selected units")
    savings = {k: marginal(units, ids, spans) for k, spans in cuts.items()}
    for k in ("backend", "llvm", "semantic_backend"):
        savings["selected_" + k] = marginal(units, chosen, cuts[k])
    savings["selected_units"] = marginal(units, chosen)
    # The reused profile routine knows only the historical lexer pair.
    measured.update(
        selected_ids=sorted(chosen), selected_units_us=savings["selected_units"],
        selected_backend_us=savings["selected_backend"]
    )

    def occupied(stages):
        return union(span for k in stages for rows in cuts[k].values() for span in rows)

    compiler = SEMANTICS | (report.ELIGIBLE - LLVM)
    llvm = occupied({"llvm"})
    rustc = occupied(compiler)
    either = occupied({"semantic_backend"})
    measured["overlap_us"] = dict(
        llvm=llvm,
        rustc=rustc,
        both=llvm + rustc - either,
        rustc_alone=either - llvm,
        llvm_alone=either - rustc,
        neither=measured["wall_us"] - either,
    )
    require(savings["backend"] == measured["all_backend_us"], "inconsistent backend replay")
    require(
        0
        <= savings["llvm"]
        <= savings["backend"]
        <= savings["semantic_backend"]
        <= measured["all_compilers_us"],
        "nonmonotonic savings",
    )
    time_by_active = Counter()
    active = last = 0
    for t, change in sorted(busy):
        time_by_active[active] += t - last
        active += change
        last = t
    wall = measured["wall_us"]
    time_by_active[0] += wall - last
    require(active == 0 and min(time_by_active.values()) >= 0, "bad overlap")
    measured.update(
        active_compilers_us=time_by_active,
        saved_us=savings,
        modeled={k: wall / (wall - v) for k, v in savings.items()},
    )


def profile(root, selection):
    measureme = control.ROOT / "runs/measureme"
    require(
        control.output("git", "rev-parse", "HEAD", cwd=measureme)
        == "d3d4cac8b18d53b55e6d5425371a4422c9d83c86"
        and not control.output("git", "status", "--porcelain", cwd=measureme),
        "measureme",
    )
    rows = {}
    for name in corpus.cases():
        row = rows[name] = profiles.profile(root, name)
        segment(root, name, row, selection[name])
        print(name, row["wall_us"], row["saved_us"], flush=True)
    modeled = {k: geometric_mean(r["modeled"][k] for r in rows.values()) for k in row["modeled"]}
    save(root / "results.json", dict(packages=rows, modeled=modeled))
    print(modeled, flush=True)
