"""One device proof batch per pinned rustc invocation, before code generation."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "live-regions"))
from build import build, replace
import experiment as ex


def instrument(src):
    (src / "proof.rs").write_text((HERE / "proof.rs").read_text())
    path = src / "lib.rs"
    replace(
        path,
        "pub use region_infer::{begin,finish,snapshot};",
        "mod proof;\npub use proof::prove_crate;\npub use region_infer::{begin,finish,snapshot};",
    )
    path = src / "type_check/mod.rs"
    replace(
        path,
        "struct TypeChecker<'a, 'tcx> {",
        "struct TypeChecker<'a, 'tcx> {\n    proofs: Option<crate::proof::Batch>,",
    )
    replace(
        path,
        "let mut typeck = TypeChecker {",
        "let mut typeck = TypeChecker {\n        proofs:None,",
    )
    replace(
        path,
        "    typeck.visit_body(body);",
        """    typeck.proofs=Some(crate::proof::Batch::new());
    typeck.visit_body(body);
    typeck.proofs.take().unwrap().enqueue();""",
    )
    path = src / "type_check/canonical.rs"
    marker = """        let predicate = clause.upcast(self.tcx()).upcast(self.tcx());
        let _: Result<(), ErrorGuaranteed> = self.fully_perform_op(
            locations,
            category,
            param_env.and(type_op::prove_predicate::ProvePredicate { predicate }),
        );"""
    replace(
        path,
        marker,
        """        let predicate = clause.upcast(self.tcx()).upcast(self.tcx());
        let audit=if let Some(batch)=self.proofs.as_mut()
            && batch.admit(self.infcx.tcx,param_env,predicate){
            if !batch.audit(){return}
            Some((self.constraints.outlives_constraints.outlives().len(),
                self.constraints.type_tests.len(),self.infcx.universe(),std::time::Instant::now()))
        }else{None};
        let result: Result<(), ErrorGuaranteed> = self.fully_perform_op(
            locations,
            category,
            param_env.and(type_op::prove_predicate::ProvePredicate { predicate }),
        );
        if let Some((edges,tests,universe,tick))=audit{
            self.proofs.as_mut().unwrap().checked(tick.elapsed().as_nanos() as u64);
            assert!(result.is_ok());
            assert_eq!(edges,self.constraints.outlives_constraints.outlives().len(),"edges {predicate:?}");
            assert_eq!(tests,self.constraints.type_tests.len(),"tests {predicate:?}");
            assert_eq!(universe,self.infcx.universe());
        }""",
    )
    path = src / "region_infer/region_context.rs"
    replace(
        path,
        "pub fn begin(mode: &str) {",
        """pub fn begin(mode: &str) {
    crate::proof::begin(mode);
    let mode="cpu";""",
    )
    replace(path, "pub fn finish() {", "pub fn finish() {\n    crate::proof::finish();")
    replace(
        path,
        "pub fn snapshot() -> [u64; 10] {",
        """pub fn snapshot()->[u64;22]{
    let mut result=[0;22];
    result[..10].copy_from_slice(&solver_snapshot());
    result[10..].copy_from_slice(&crate::proof::metrics());
    result
}
fn solver_snapshot() -> [u64; 10] {""",
    )


def compile_worker(work):
    build(
        work,
        instrument,
        grid_flags=("-DLIVE_PROOFS",),
        driver_flags=("--cfg", "live_proofs"),
    )


if __name__ == "__main__":
    ex.main(compiler=compile_worker, proofs=True)
