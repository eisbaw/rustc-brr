"""Combine independent crate proofs with GPU production of live MIR obligations."""

from pathlib import Path
import sys
import json

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "crate-proofs"))
from run import ex, build, instrument, replace


def inject(src):
    instrument(src)
    path = src / "proof.rs"
    replace(
        path, "assert_eq!(c[8],", "assert_eq!(c[8]+crate::type_check::goals::finish(),"
    )
    replace(
        path,
        "    pub(crate) fn audit(&self)",
        "    pub(crate) fn worker(&self)->bool{self.worker}\n    pub(crate) fn audit(&self)",
    )
    folder = src / "type_check"
    (folder / "goals.rs").write_text((HERE / "goals.rs").read_text())
    replace(
        folder / "constraint_conversion.rs",
        "    fn convert(\n",
        "    pub(super) fn convert(\n",
    )
    path = folder / "mod.rs"
    replace(path, "mod relate_tys;", "mod relate_tys;\npub(crate) mod goals;")
    replace(
        path,
        "    proofs: Option<crate::proof::Batch>,",
        "    proofs: Option<crate::proof::Batch>,\n    goals:Option<goals::Queue<'tcx>>,",
    )
    replace(path, "        proofs:None,", "        proofs:None,goals:None,")
    replace(
        path,
        "    typeck.visit_body(body);",
        """    if typeck.proofs.as_ref().unwrap().worker(){typeck.goals=Some(Default::default());}
    typeck.visit_body(body);
    typeck.resolve();""",
    )
    replace(
        path,
        "        self.visit_body(promoted_body);",
        """        let parent=self.goals.take();
        if parent.is_some(){self.goals=Some(Default::default());}
        self.visit_body(promoted_body);
        self.resolve();
        self.goals=parent;""",
    )
    path = folder / "canonical.rs"
    replace(
        path,
        "        }else{None};\n        let result: Result<(), ErrorGuaranteed> = self.fully_perform_op(",
        """        }else{None};
        if audit.is_none() && self.schedule(predicate,locations,category){return}
        let clock=self.proofs.as_ref().is_some_and(|b|b.audit()).then(std::time::Instant::now);
        let result: Result<(), ErrorGuaranteed> = self.fully_perform_op(""",
    )
    replace(
        path,
        "self.infcx.universe(),std::time::Instant::now()))",
        "self.infcx.universe()))",
    )
    replace(
        path,
        ".checked(tick.elapsed().as_nanos() as u64);",
        ".checked(duration.unwrap());",
    )
    replace(
        path,
        "        if let Some((edges,tests,universe,tick))=audit{",
        """        let duration=clock.map(|t|t.elapsed().as_nanos() as u64);
        if let Some(ns)=duration{super::goals::charge(ns,audit.is_some());}
        if let Some((edges,tests,universe))=audit{""",
    )


def compile_worker(work):
    build(
        work,
        inject,
        grid_flags=("-DLIVE_PROOFS", "-DLIVE_GOALS"),
        driver_flags=("--cfg", "live_proofs"),
    )


KEYS = "attempts successes aliases traits references edges tests batches groups wait_ns checked solved_ns total_ns independent_ns immediate projection_edges trait_edges projection_tests ref_tests".split()


def validate(file, fields, mode, state, name):
    values = json.loads(file.with_suffix(".goals").read_text())
    ex.check(all(type(v) is int and v >= 0 for v in values), file)
    r = dict(zip(KEYS, values, strict=True))
    fields["goals"] = r
    fields["goal_counts"] = [*values[:9], *values[15:]]
    n = r["successes"]
    ex.check(n <= r["attempts"] <= fields["clauses"] - fields["admitted"], r)
    ex.check(r["batches"] <= r["groups"] <= min(r["attempts"], 8 * r["batches"]), r)
    ex.check(bool(r["batches"]) == bool(r["attempts"]) == bool(r["wait_ns"]), r)
    ex.check(max(r["aliases"], r["traits"], r["references"]) <= n, r)
    ex.check(
        r["projection_edges"] + r["trait_edges"] <= r["edges"]
        and max(r["projection_tests"], r["ref_tests"]) <= r["tests"],
        r,
    )
    ex.check(r["independent_ns"] == fields["reference_ns"], r)
    if mode == "audit":
        ex.check(
            r["checked"] == n and r["attempts"] + r["immediate"] == fields["clauses"], r
        )
        ex.check(r["solved_ns"] + r["independent_ns"] <= r["total_ns"], r)
    else:
        ex.check(not any(values[10:15]), r)
    if mode == "cpu":
        ex.check(not any(values), r)
    if name in ("serde_core", "itertools") and mode != "cpu":
        ex.check(all(r[k] > 0 for k in ("aliases", "traits", "edges", "tests")), r)
    state["groups"] += r["groups"]


if __name__ == "__main__":
    ex.main(compiler=compile_worker, proofs=validate)
