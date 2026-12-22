//! Inspect only the MIR and reachable allocations that survived a stock import.
#![feature(rustc_private)]
extern crate rustc_abi;
extern crate rustc_driver;
extern crate rustc_hir;
extern crate rustc_interface;
extern crate rustc_middle;

use rustc_driver::{Callbacks, Compilation};
use rustc_hir::def_id::{DefId, DefIndex};
use rustc_interface::interface::Compiler;
use rustc_middle::mir::interpret::{AllocId, GlobalAlloc, Scalar};
use rustc_middle::mir::pretty::MirWriter;
use rustc_middle::mir::visit::Visitor;
use rustc_middle::mir::{Body, Const, ConstOperand, ConstValue, Location};
use rustc_middle::ty::TyCtxt;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Default)]
struct Roots(BTreeMap<AllocId, Vec<Location>>);

impl<'tcx> Visitor<'tcx> for Roots {
    fn visit_const_operand(&mut self, value: &ConstOperand<'tcx>, at: Location) {
        let Const::Val(val, _) = value.const_ else {
            return;
        };
        let alloc = match val {
            ConstValue::Slice { alloc_id, .. } | ConstValue::Indirect { alloc_id, .. } => alloc_id,
            ConstValue::Scalar(Scalar::Ptr(p, _)) => p.provenance.alloc_id(),
            _ => return,
        };
        self.0.entry(alloc).or_default().push(at);
    }
}

fn describe<'tcx>(
    tcx: TyCtxt<'tcx>,
    def: DefId,
    label: &str,
    body: &Body<'tcx>,
    todo: &mut BTreeSet<AllocId>,
) {
    let owner = def.index.as_u32();
    println!(
        "body {owner} {label} {} {} {} {}",
        body.arg_count,
        body.local_decls.len(),
        body.basic_blocks.len(),
        tcx.def_path_str(def)
    );
    let mut roots = Roots::default();
    roots.visit_body(body);
    for (id, locations) in roots.0 {
        todo.insert(id);
        for at in locations {
            println!("root {owner} {label} {at:?} {id:?}");
        }
    }
    let mut text = vec![];
    MirWriter::new(tcx).write_mir_fn(body, &mut text).unwrap();
    println!("mir {owner} {label} {:?}", String::from_utf8(text).unwrap());
}

struct Inspect;
impl Callbacks for Inspect {
    fn after_expansion<'tcx>(&mut self, _: &Compiler, tcx: TyCtxt<'tcx>) -> Compilation {
        let krate = tcx
            .crates(())
            .iter()
            .copied()
            .find(|&c| tcx.crate_name(c).as_str() == "rustc_lexer")
            .unwrap();
        let mut todo = BTreeSet::new();
        for n in 0..tcx.num_extern_def_ids(krate) {
            let id = DefId {
                krate,
                index: DefIndex::from_u32(n as u32),
            };
            if matches!(tcx.def_kind(id), rustc_hir::def::DefKind::Fn | rustc_hir::def::DefKind::AssocFn) {
                let values = tcx.deduced_param_attrs(id).iter()
                    .map(|attr| attr.usage.bits().to_string())
                    .collect::<Vec<_>>().join(",");
                println!("attrs {n} {}", if values.is_empty() { "-" } else { &values });
            }
            if let Some((value, ty)) = tcx.trivial_const(id) {
                println!("scalar {n} {} {ty:?} {value:?}", tcx.def_path_str(id));
            }
            if !tcx.is_mir_available(id) {
                continue;
            }
            describe(tcx, id, "optimized", tcx.optimized_mir(id), &mut todo);
            for (p, body) in tcx.promoted_mir(id).iter().enumerate() {
                describe(tcx, id, &format!("promoted{p}"), body, &mut todo);
            }
        }
        let mut seen = BTreeSet::new();
        while let Some(id) = todo.pop_first() {
            if !seen.insert(id) {
                continue;
            }
            let GlobalAlloc::Memory(mem) = tcx.global_alloc(id) else {
                panic!("non-memory value {id:?}");
            };
            let a = mem.inner();
            let bytes = a.inspect_with_uninit_and_ptr_outside_interpreter(0..a.len());
            let mut data = String::new();
            for (i, b) in bytes.iter().enumerate() {
                if a.init_mask().get(rustc_abi::Size::from_bytes(i)) {
                    data.push_str(&format!("{b:02x}"));
                } else {
                    data.push_str("??");
                }
            }
            println!(
                "memory {id:?} {} {:?} {data}",
                a.align.bytes(),
                a.mutability
            );
            for &(offset, p) in a.provenance().ptrs().iter() {
                println!("edge {id:?} {} {:?}", offset.bytes(), p.alloc_id());
                todo.insert(p.alloc_id());
            }
        }
        Compilation::Stop
    }
}

fn main() {
    rustc_driver::compiler_entrypoint(&std::env::args().collect::<Vec<_>>(), &mut Inspect);
}
