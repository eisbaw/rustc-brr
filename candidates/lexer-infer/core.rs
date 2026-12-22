//! Read external declarations with the pristine stage1 driver. The input
//! crate is empty. No local trait obligations or lexer bodies exist here.
#![feature(rustc_private)]
extern crate rustc_driver;
extern crate rustc_hir;
extern crate rustc_interface;
extern crate rustc_middle;

use rustc_driver::{Callbacks, Compilation};
use rustc_hir::def_id::{DefId, DefIndex};
use rustc_interface::interface::Compiler;
use rustc_middle::ty::TyCtxt;

struct Core;
impl Callbacks for Core {
    fn after_expansion<'tcx>(&mut self, _: &Compiler, tcx: TyCtxt<'tcx>) -> Compilation {
        let krate = tcx.crates(()).iter().copied().find(|&c| tcx.crate_name(c).as_str() == "core").unwrap();
        println!("core {:?}", tcx.crate_hash(krate));
        for idx in [
            5127, 5130, 7116, 7149, 7212, 11309, 12107, 12142, 12144, 13228, 16707, 17443,
            30979, 44822, 45243, 45246, 48189,
        ] {
            let id = DefId { krate, index: DefIndex::from_u32(idx) };
            let arity = tcx.generics_of(id).count();
            let signature = tcx.fn_sig(id).skip_binder();
            let name = tcx.def_path_str(id);
            println!("fn {idx} {arity} {name} {signature:?}");
            if matches!(idx, 5127 | 5130 | 11309 | 30979) {
                for candidate in tcx.all_impls(tcx.parent(id)).filter(|d| d.krate == krate) {
                    let trait_ref = tcx.impl_trait_ref(candidate).skip_binder();
                    let ty = trait_ref.self_ty();
                    let Some(def) = ty.ty_adt_def() else { continue };
                    if !matches!(def.did().index.as_u32(), 45239 | 44817 | 47451) { continue; }
                    println!("impl {idx} {} {trait_ref:?}", candidate.index.as_u32());
                    for item in tcx.associated_items(candidate).in_definition_order() {
                        if matches!(item.kind, rustc_middle::ty::AssocKind::Type { .. }) {
                            let t = tcx.type_of(item.def_id).skip_binder();
                            println!("assoc {idx} {} {t:?}", item.name());
                        }
                    }
                }
            }
        }
        Compilation::Stop
    }
}

fn main() {
    rustc_driver::compiler_entrypoint(&std::env::args().collect::<Vec<_>>(), &mut Core);
}
