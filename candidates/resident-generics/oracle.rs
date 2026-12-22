//! Independent control linked with the pristine compiler. Never a worker input.
#![feature(rustc_private)]
extern crate rustc_driver;
extern crate rustc_hir;
extern crate rustc_interface;
extern crate rustc_middle;

use rustc_driver::{Callbacks, Compilation};
use rustc_hir::{Node, def_id::LocalDefId};
use rustc_interface::interface::Compiler;
use rustc_middle::ty::{self, Ty, TyCtxt};

fn shape<'tcx>(tcx: TyCtxt<'tcx>, owner: LocalDefId, t: Ty<'tcx>) -> String {
    match t.kind() {
        ty::Ref(_, inner, m) => format!(
            "{}{}",
            if m.is_mut() { "&mut " } else { "&" },
            shape(tcx, owner, inner)
        ),
        ty::Param(p) => {
            let item = tcx.generics_of(owner).param_at(p.index as usize, tcx);
            format!("P{}", item.def_id.index.as_u32())
        }
        ty::Adt(d, _) => format!("A{}.{}", d.did().krate.as_u32(), d.did().index.as_u32()),
        ty::Tuple(parts) => format!("T{}", parts.len()),
        ty::Bool | ty::Char | ty::Uint(_) | ty::Int(_) | ty::Float(_) | ty::Never | ty::Str => {
            format!("{t:?}")
        }
        _ => "?".into(),
    }
}

struct Read;
impl Callbacks for Read {
    fn after_analysis<'tcx>(&mut self, _: &Compiler, tcx: TyCtxt<'tcx>) -> Compilation {
        for root in tcx
            .hir_body_owners()
            .filter(|&id| tcx.typeck_root_def_id_local(id) == id)
        {
            let results = tcx.typeck_root(root);
            let owner = results.hir_owner;
            for (local, n) in tcx.hir_owner_nodes(owner).nodes.iter_enumerated() {
                let Node::Expr(expr) = n.node else { continue };
                let id = expr.hir_id;
                if let Some(t) = results.node_type_opt(id) {
                    println!(
                        "{} {} {} {} {}",
                        owner.def_id.local_def_index.as_u32(),
                        local.as_u32(),
                        expr.span.lo().0,
                        expr.span.hi().0,
                        shape(tcx, owner.def_id, t)
                    );
                }
            }
        }
        Compilation::Stop
    }
}
fn main() {
    rustc_driver::compiler_entrypoint(&std::env::args().collect::<Vec<_>>(), &mut Read);
}
