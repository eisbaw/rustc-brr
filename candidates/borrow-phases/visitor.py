"""Measure exclusive elapsed intervals inside the actual CPU MIR visitor."""

import json
from pathlib import Path
from build import replace
from experiment import check

KEYS = "body local statement terminator operand place sized relate normalize deep trait well_formed projection outlives other_proof convert".split()


def instrument(src):
    (src / "visitor.rs").write_text(Path(__file__).with_suffix(".rs").read_text())
    path = src / "lib.rs"
    replace(
        path,
        "pub use region_infer::{begin,finish,snapshot};",
        "mod visitor;\npub use region_infer::{begin,finish,snapshot};",
    )
    path = src / "region_infer/region_context.rs"
    replace(path, "pub fn finish() {", "pub fn finish() {\n    crate::visitor::save();")
    folder = src / "type_check"
    path = folder / "mod.rs"
    replace(
        path,
        "    typeck.visit_body(body);",
        "    { let _root=crate::visitor::enter(0); typeck.visit_body(body); }",
    )
    for idx, fn in enumerate(
        (
            "visit_local_decl",
            "visit_statement",
            "visit_terminator",
            "visit_operand",
            "visit_place",
            "ensure_place_sized",
        ),
        1,
    ):
        (line,) = [
            line
            for line in path.read_text().splitlines()
            if line.startswith("    fn " + fn + "(")
        ]
        check(line.endswith("{"), line)
        replace(
            path, line, line + f"\n        let _clock=crate::visitor::enter({idx});"
        )

    def before(file, marker, num):
        replace(
            folder / file,
            marker,
            f"let _clock=crate::visitor::enter({num});\n        " + marker,
        )

    before(
        "relate_tys.rs",
        "NllTypeRelating::new(self, locations, category, UniverseInfo::relate(a, b), v)",
        7,
    )
    before(
        "canonical.rs",
        "let result: Result<_, ErrorGuaranteed> = self.fully_perform_op(\n            location.to_locations(),\n            category,\n            param_env.and(type_op::normalize::Normalize { value }),",
        8,
    )
    before(
        "canonical.rs",
        "self.fully_perform_op(\n            location.to_locations(),\n            ConstraintCategory::Boring,\n            self.infcx.param_env.and(type_op::normalize::Normalize { value }),",
        9,
    )
    replace(
        folder / "canonical.rs",
        "let predicate = clause.upcast(self.tcx()).upcast(self.tcx());",
        """let predicate:ty::Predicate<'tcx> = clause.upcast(self.tcx()).upcast(self.tcx());
        let _clock=crate::visitor::enter(match predicate.kind().skip_binder(){
            ty::PredicateKind::Clause(ty::ClauseKind::Trait(_))=>10,
            ty::PredicateKind::Clause(ty::ClauseKind::WellFormed(_))=>11,
            ty::PredicateKind::Clause(ty::ClauseKind::Projection(_))=>12,
            ty::PredicateKind::Clause(ty::ClauseKind::RegionOutlives(_)|ty::ClauseKind::TypeOutlives(_))=>13,
            _=>14,
        });""",
    )
    before("canonical.rs", "constraint_conversion::ConstraintConversion::new(", 15)


def read(folder, row):
    pid, total, ns, calls = json.loads((folder / "visitor.json").read_text())
    check(pid == row["pid"] and total == sum(ns) > 0 and calls[0] == row["solves"], row)
    check(all(calls[i] > 0 and ns[i] > 0 for i in (1, 2, 3, 7, 8, 11)), calls)
    return dict(
        total_ns=total,
        ns=dict(zip(KEYS, ns, strict=True)),
        calls=dict(zip(KEYS, calls, strict=True)),
        fraction=sum(ns[8:15]) / total,
    )
