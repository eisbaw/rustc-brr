"""Replace live MIR structural relations inside the pinned GX10 compiler."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "live-regions"))
from build import build, replace
import experiment as ex


def instrument(src):
    folder = src / "type_check"
    (folder / "batch.rs").write_text((HERE / "batch.rs").read_text())
    path = folder / "mod.rs"
    replace(path, "use std::rc::Rc;", "pub(crate) mod batch;\nuse std::rc::Rc;")
    replace(
        path,
        "struct TypeChecker<'a, 'tcx> {",
        "struct TypeChecker<'a, 'tcx> {\n    batch: Option<batch::Batch<'tcx>>,",
    )
    replace(
        path,
        "let mut typeck = TypeChecker {",
        "let mut typeck = TypeChecker {\n        batch:None,",
    )
    replace(
        path,
        "    typeck.visit_body(body);",
        """    let tick=std::time::Instant::now();
    typeck.batch=Some(batch::Batch::start());
    typeck.visit_body(body);
    typeck.materialize();
    batch::elapsed(tick);""",
    )
    replace(
        path,
        "        self.visit_body(promoted_body);",
        """        let parent=self.batch.replace(batch::Batch::start());
        self.visit_body(promoted_body);
        self.materialize();
        self.batch=parent;""",
    )
    path = folder / "relate_tys.rs"
    marker = "        NllTypeRelating::new(self, locations, category, UniverseInfo::relate(a, b), v)"
    replace(
        path,
        marker,
        """        if self.defer(a,v,b,locations,category){return Ok(())}
        self.cpu_relation(a,v,b,locations,category)
    }

    pub(super) fn cpu_relation(&mut self,a:Ty<'tcx>,v:ty::Variance,b:Ty<'tcx>,
        locations:Locations,category:ConstraintCategory<'tcx>)->Result<(),NoSolution>{
"""
        + marker,
    )
    # Keep propagation on CPU. The lifetime service's GPU grid is replaced
    # at compile time. No additional device trip after creating constraints.
    path = src / "region_infer/region_context.rs"
    replace(
        path,
        "pub fn begin(mode: &str) {",
        """pub fn begin(mode: &str) {
    crate::type_check::batch::begin(mode);
    let mode="cpu";""",
    )
    replace(
        path,
        "pub fn finish() {",
        "pub fn finish() {\n    crate::type_check::batch::finish();",
    )
    replace(
        path,
        "pub fn snapshot() -> [u64; 10] {",
        """pub fn snapshot()->[u64;20]{
    let mut result=[0;20];
    result[..10].copy_from_slice(&solver_snapshot());
    result[10..].copy_from_slice(&crate::type_check::batch::metrics());
    result
}
fn solver_snapshot() -> [u64; 10] {""",
    )


def compile_worker(work):
    build(work, instrument, grid_flags=("-DLIVE_TYPES",))


if __name__ == "__main__":
    ex.main(compiler=compile_worker, relations=True)
