//! Extract the external declaration inventory from an empty crate.
#![feature(rustc_private)]
extern crate rustc_driver;
extern crate rustc_hir;
extern crate rustc_interface;
extern crate rustc_middle;
extern crate rustc_span;

use rustc_driver::{Callbacks, Compilation};
use rustc_hir::def_id::{DefId, DefIndex};
use rustc_interface::interface::Compiler;
use rustc_middle::ty::TyCtxt;
use rustc_span::sym;

struct Core;
impl Callbacks for Core {
    fn after_expansion<'tcx>(&mut self, _: &Compiler, tcx: TyCtxt<'tcx>) -> Compilation {
        let krate = tcx.crates(()).iter().copied().find(|&c| tcx.crate_name(c).as_str() == "core").unwrap();
        let core = |idx| DefId { krate, index: DefIndex::from_u32(idx) };
        let lang = tcx.lang_items();
        println!("core {:?}", tcx.crate_hash(krate));
        for idx in [
            3789, 5127, 5130, 7115, 10859, 11309, 11329, 12121, 12122, 12561, 13206, 16707,
            17443, 40958, 44822, 45243, 45246, 48189, 48190,
        ] {
            let id = core(idx);
            let name = tcx.def_path_str(id);
            let signature = tcx.fn_sig(id).skip_binder();
            println!("fn {idx} {} {name} {signature:?}", tcx.generics_of(id).count());
            if idx == 10859 {
                println!("bounds {idx} {:?}", tcx.clauses_of(id).clauses);
            }
        }
        let index = lang.index_trait().unwrap();
        let slice = tcx.get_diagnostic_item(sym::SliceIndex).unwrap();
        let callable = lang.fn_mut_trait().unwrap();
        assert_eq!(lang.range_from_struct().unwrap(), core(41017));
        println!("FnMut {} {:?}", callable.index.as_u32(), tcx.explicit_super_clauses_of(callable).skip_binder());
        for id in [tcx.parent(core(3789)), tcx.parent(core(5127)), tcx.parent(core(5130)),
                   core(11307), index, slice] {
            for candidate in tcx.all_impls(id).filter(|d| d.krate == krate) {
                let trait_ref = tcx.impl_trait_ref(candidate).skip_binder();
                let ty = trait_ref.self_ty();
                let did = ty.ty_adt_def().map(|def| def.did().index.as_u32());
                if !(id == index && ty.is_str() ||
                     id == slice && did == Some(41017) && trait_ref.args.type_at(1).is_str() ||
                     id != slice && id != index && matches!(did, Some(43409 | 44817 | 47451))) {
                    continue;
                }
                let idx = candidate.index.as_u32();
                println!("impl {} {idx} {trait_ref:?}", tcx.def_path_str(id));
                println!("bounds {idx} {:?}", tcx.clauses_of(candidate).clauses);
                for item in tcx.associated_items(candidate).in_definition_order() {
                    if matches!(item.kind, rustc_middle::ty::AssocKind::Type { .. }) {
                        println!("assoc {idx} {} {:?}", item.name(), tcx.type_of(item.def_id).skip_binder());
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
