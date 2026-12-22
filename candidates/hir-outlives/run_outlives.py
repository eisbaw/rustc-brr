"""Audit rustc's type-outlives effects for CUDA well-formedness of references."""

from pathlib import Path
from functools import partial
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "hir-fulfillment"))
import run_selection as s  # noqa: E402
from run_selection import ex, h, replace  # noqa: E402


def extend(path):
    # Enable this only in the HIR selector. MIR needs its original
    # constraint conversion at the correct location and category.
    replace(path, "ty::Ref(_, u, _) if u.is_global() => {", "ty::Ref(_, u, _) => {")
    replace(
        path,
        "                if self.batch.admit(infcx.tcx, goal.param_env, resolved) {",
        """                if self.batch.admit(infcx.tcx, goal.param_env, resolved) {
                    let facts=Effects::collect(infcx,resolved,self.batch.audit());""",
    )
    replace(
        path,
        "                        return Ok(GoalEvaluation {",
        """                        facts.apply(infcx,o.cause.span);
                        return Ok(GoalEvaluation {""",
    )
    replace(path, "pending = Some(goal);", "pending = Some((goal,facts));")
    replace(
        path,
        "if let Some(p) = pending {",
        "if let Some((p,facts)) = pending {\n            facts.compare(infcx);",
    )
    replace(
        path,
        "pub fn finish() -> u64 {",
        "pub fn finish() -> u64 {\n    write_effects();",
    )
    with path.open("a") as f:
        f.write("\n" + (HERE / "outlives.rs").read_text())


def compile_worker(work):
    s.compile_worker(work, provider=partial(s.selection, extend=extend))


def validate(file, fields, mode, state, name):
    s.validate(file, fields, mode, state, name)
    a = json.loads(file.with_suffix(".effects").read_text())
    ex.check(all(type(n) is int and n >= 0 for n in a), file)
    goals, facts, checked = a
    fields["effects"] = a
    q = fields["selection"]
    ex.check(bool(facts) == bool(goals) and goals <= min(facts, q["composite"]), a)
    ex.check(checked == (facts if mode == "audit" else 0), a)
    if name == "serde_derive":
        ex.check(goals > 0 and q["wf"] == 35348 and q["evaluations"] == 47946, (q, a))


def coverage(sample):
    return s.coverage(sample), sorted(
        (r["name"], *r["effects"][:2]) for r in sample["rows"]
    )


def report(sample):
    s.report(sample)
    (row,) = [r for r in sample["rows"] if r["name"] == "serde_derive"]
    print(
        "serde_derive outlives goals, effects and audit count",
        row["effects"],
        flush=True,
    )


if __name__ == "__main__":
    h.main(
        compiler=compile_worker,
        check=validate,
        prefix="hir-outlives-",
        extra_coverage=coverage,
        report=report,
    )
