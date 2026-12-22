// Private clean-build prototype. Each rustc process owns one query cache.
// No TyCtxt pointer, HIR reference or provider result crosses that boundary.
#![feature(rustc_private)]
extern crate rustc_data_structures;
extern crate rustc_driver;
extern crate rustc_hashes;
extern crate rustc_hir as hir;
extern crate rustc_interface;
extern crate rustc_middle;
extern crate rustc_span;

use hir::def::{DefKind, Res};
use hir::def_id::{DefId, DefIndex, LOCAL_CRATE, LocalDefId};
use rustc_data_structures::stable_hash::{StableHash, StableHasher};
use rustc_middle::traits::{ObligationCause, ObligationCauseCode as Cause, WellFormedLoc};
use rustc_middle::ty::{self, CallerBoundsIterator, Ty, TyCtxt, TypeckResults};
use std::collections::BTreeMap;
use std::sync::{
    OnceLock,
    atomic::{AtomicU64, Ordering::Relaxed},
};
use std::time::Instant;

unsafe extern "C" {
    fn live_start();
    fn live_stop() -> u64;
    fn live_submit(data: *mut u32);
    fn host_bodies(data: *mut u32);
}
type Root = for<'tcx> fn(TyCtxt<'tcx>, LocalDefId) -> &'tcx TypeckResults<'tcx>;
static BASE: OnceLock<Root> = OnceLock::new();
static CACHE: OnceLock<BTreeMap<u32, [u32; 16]>> = OnceLock::new();
static MODE: OnceLock<String> = OnceLock::new();
static STATS: [AtomicU64; 13] = [const { AtomicU64::new(0) }; 13];
fn add(k: usize, n: u64) {
    STATS[k].fetch_add(n, Relaxed);
}
fn mode() -> &'static str {
    MODE.get().unwrap()
}
fn local(i: u32) -> DefId {
    DefId {
        krate: LOCAL_CRATE,
        index: DefIndex::from_u32(i),
    }
}
fn key(id: DefId) -> Option<u32> {
    id.is_local().then(|| id.index.as_u32())
}
fn var(t: Ty<'_>) -> Option<u32> {
    if let ty::Param(p) = t.kind() {
        Some(p.index)
    } else {
        None
    }
}
fn life(a: ty::GenericArgs<'_>) -> Option<u32> {
    if a.len() != 2 {
        return None;
    }
    let ty::GenericArgKind::Lifetime(r) = a[1].kind() else {
        return None;
    };
    if let ty::ReEarlyParam(p) = r.kind() {
        Some(p.index + 1)
    } else {
        None
    }
}
fn projection(t: Ty<'_>) -> Option<(DefId, Ty<'_>, u32)> {
    let ty::Alias(
        _,
        ty::AliasTy {
            kind: ty::Projection { def_id },
            args,
            ..
        },
    ) = t.kind()
    else {
        return None;
    };
    Some((def_id, args.type_at(0), life(args)?))
}
fn pair(t: Ty<'_>) -> Option<(ty::AdtDef<'_>, Ty<'_>, Ty<'_>)> {
    let ty::Adt(def, args) = t.kind() else {
        return None;
    };
    if args.len() != 2 {
        return None;
    }
    Some((def, args[0].as_type()?, args[1].as_type()?))
}

// In this family the method's own generic is constrained by Sized and
// one trait with an early lifetime shared with the receiver trait.
fn declaration(tcx: TyCtxt<'_>, item: &ty::AssocItem) -> Option<[u32; 12]> {
    if !item.is_method() {
        return None;
    }
    let id = item.def_id;
    let owner = tcx.parent(id);
    let sig = tcx
        .fn_sig(id)
        .instantiate_identity()
        .skip_norm_wip()
        .no_bound_vars()?;
    let &[a, b] = sig.inputs() else { return None };
    if tcx.generics_of(id).count() != 3 || sig.safety().is_unsafe() {
        return None;
    }
    let (ret, v, e) = pair(sig.output())?;
    let (val, vty, lv) = projection(v)?;
    let (err, ety, le) = projection(e)?;
    if lv != 2 || le != 2 || tcx.parent(err) != owner {
        return None;
    }
    let trait_id = tcx.parent(val);
    let mut predicates = tcx.clauses_of(id).instantiate_own_identity();
    for (i, want) in [tcx.lang_items().sized_trait()?, trait_id]
        .into_iter()
        .enumerate()
    {
        let c = predicates
            .next()?
            .0
            .skip_norm_wip()
            .as_trait_clause()?
            .no_bound_vars()?;
        if c.def_id() != want
            || c.polarity != ty::ClausePolarity::Positive
            || var(c.self_ty())? != 2
            || (i == 1 && life(c.trait_ref.args)? != 2)
        {
            return None;
        }
    }
    if predicates.next().is_some() {
        return None;
    }
    Some([
        item.name().as_u32(),
        key(id)?,
        key(owner)?,
        var(a)?,
        var(b)?,
        ret.did().krate.as_u32(),
        ret.did().index.as_u32(),
        key(val)?,
        key(err)?,
        key(trait_id)?,
        var(vty)?,
        var(ety)?,
    ])
}

struct Syntax<'tcx> {
    body: &'tcx hir::Body<'tcx>,
    block: &'tcx hir::Block<'tcx>,
    call: &'tcx hir::Expr<'tcx>,
    segment: &'tcx hir::PathSegment<'tcx>,
    uses: [&'tcx hir::Expr<'tcx>; 2],
}
fn syntax<'tcx>(tcx: TyCtxt<'tcx>, id: LocalDefId) -> Option<Syntax<'tcx>> {
    let body = tcx.hir_body_owned_by(id);
    let hir::ExprKind::Block(block, None) = body.value.kind else {
        return None;
    };
    if !block.stmts.is_empty() || block.targeted_by_break || body.params.len() != 2 {
        return None;
    }
    let call = block.expr?;
    let hir::ExprKind::MethodCall(segment, rcv, [arg], _) = call.kind else {
        return None;
    };
    if segment.args.is_some() {
        return None;
    }
    Some(Syntax {
        body,
        block,
        call,
        segment,
        uses: [rcv, arg],
    })
}
#[derive(Default)]
struct Packet {
    tables: BTreeMap<u32, (u32, u32)>,
    extra: Vec<u32>,
    jobs: Vec<[u32; 24]>,
}
impl Packet {
    fn encode(&mut self, tcx: TyCtxt<'_>, id: LocalDefId) -> Option<()> {
        if tcx.def_kind(id) != DefKind::AssocFn {
            return None;
        }
        let s = syntax(tcx, id)?;
        let mut b = [0; 24];
        b[0] = id.local_def_index.as_u32();
        b[1] = s.segment.ident.name.as_u32();
        for j in 0..2 {
            let hir::PatKind::Binding(hir::BindingMode::NONE, bind, _, None) =
                s.body.params[j].pat.kind
            else {
                return None;
            };
            let hir::ExprKind::Path(hir::QPath::Resolved(None, path)) = s.uses[j].kind else {
                return None;
            };
            let Res::Local(src) = path.res else {
                return None;
            };
            if bind.owner != src.owner || bind != s.body.params[j].pat.hir_id {
                return None;
            }
            b[2 + j] = src.local_id.as_u32();
            b[4 + j] = bind.local_id.as_u32();
        }
        let imp = tcx.trait_impl_of_assoc(id.to_def_id())?;
        let tr = tcx.impl_trait_ref(imp).skip_binder();
        let owner = tr.def_id;
        b[8] = key(owner)?;
        b[9] = life(tr.args)?;
        let sig = tcx
            .fn_sig(id)
            .instantiate_identity()
            .skip_norm_wip()
            .no_bound_vars()?;
        let &[this, arg] = sig.inputs() else {
            return None;
        };
        let ty::Adt(def, params) = this.kind() else {
            return None;
        };
        if !def.did().is_local() {
            return None;
        }
        if tcx.inherent_impls(def.did()).iter().any(|&imp| {
            tcx.associated_items(imp)
                .in_definition_order()
                .any(|i| i.is_method() && i.name() == s.segment.ident.name)
        }) {
            return None;
        }
        if this != tr.self_ty()
            || def
                .sizedness_constraint(tcx, ty::SizedTraitKind::Sized)
                .is_some()
            || !params.iter().all(|p| {
                matches!(
                    p.kind(),
                    ty::GenericArgKind::Lifetime(_) | ty::GenericArgKind::Type(_)
                )
            })
        {
            return None;
        }
        let (ret, v, e) = pair(sig.output())?;
        let (val, vty, lv) = projection(v)?;
        let (err, ety, le) = projection(e)?;
        if lv != b[9] || le != lv || tcx.parent(err) != owner || ety != this {
            return None;
        }
        let impl_ty = *tcx.impl_item_implementor_ids(imp).get(&err)?;
        let err_ty = tcx.type_of(impl_ty).instantiate_identity().skip_norm_wip();
        // A concrete receiver is identified by its local ADT index. The
        // high bit distinguishes it from generic parameters in this method.
        b[6] = key(def.did())? | (1 << 31);
        b[7] = var(arg)? + 2;
        b[10] = ret.did().krate.as_u32();
        b[11] = ret.did().index.as_u32();
        b[12] = key(val)?;
        b[13] = key(err)?;
        b[14] = key(tcx.parent(val))?;
        b[15] = var(vty)? + 2;
        b[16] = b[6];
        b[21] = b[6];
        b[22] = var(err_ty)? + 2;
        // 0 is reserved as the nonlocal Sized trait key.
        let sized = tcx.lang_items().sized_trait()?;
        let (offset, count) = *self.tables.entry(b[8]).or_insert_with(|| {
            let offset = self.extra.len();
            for item in tcx.associated_items(owner).in_definition_order() {
                if let Some(row) = declaration(tcx, item) {
                    self.extra.extend(row);
                }
            }
            (offset as u32, ((self.extra.len() - offset) / 12) as u32)
        });
        if count == 0 {
            return None;
        }
        b[17] = offset;
        b[18] = count;
        b[19] = self.extra.len() as u32;
        for clause in tcx.param_env(id).caller_bounds().all_clauses(tcx).iter() {
            if let Some(ty::ClauseKind::Trait(c)) = clause.no_bound_vars()
                && c.polarity == ty::ClausePolarity::Positive
                && let Some(p) = var(c.self_ty())
            {
                if c.def_id() == sized {
                    self.extra.extend([p + 2, 0, 0]);
                } else if let Some(t) = key(c.def_id())
                    && let Some(l) = life(c.trait_ref.args)
                {
                    self.extra.extend([p + 2, t, l]);
                }
            }
        }
        b[20] = (self.extra.len() as u32 - b[19]) / 3;
        self.jobs.push(b);
        Some(())
    }
    fn run(self) -> BTreeMap<u32, [u32; 16]> {
        let n = self.jobs.len();
        let mut map = BTreeMap::new();
        if n == 0 {
            return map;
        }
        let base = 3 + 24 * n;
        let input = base + self.extra.len();
        assert!(input + 16 * n <= 32 * 1024 * 1024);
        let mut packet = Vec::with_capacity(input + 16 * n);
        packet.extend([input as u32, (n * 16) as u32, n as u32]);
        for mut job in self.jobs.iter().copied() {
            job[17] += base as u32;
            job[19] += base as u32;
            packet.extend(job);
        }
        packet.extend(self.extra);
        packet.resize(input + 16 * n, u32::MAX);
        let t = Instant::now();
        if mode() == "cpu" {
            unsafe { host_bodies(packet.as_mut_ptr()) }
        } else {
            unsafe { live_submit(packet.as_mut_ptr()) }
        }
        add(7, t.elapsed().as_nanos() as u64);
        add(0, n as u64);
        add(1, 1);
        for (job, out) in self.jobs.iter().zip(packet[input..].chunks_exact(16)) {
            assert_eq!(job[0], out[1], "missing body result");
            match out[0] {
                2 => {
                    assert!(map.insert(job[0], out.try_into().unwrap()).is_none());
                }
                1 => {}
                _ => panic!("invalid body verdict {job:?} {out:?}"),
            }
        }
        add(2, map.len() as u64);
        map
    }
}

fn materialize<'tcx>(tcx: TyCtxt<'tcx>, id: LocalDefId, out: &[u32; 16]) -> TypeckResults<'tcx> {
    let s = syntax(tcx, id).unwrap();
    let own = tcx.local_def_id_to_hir_id(id);
    let mut result = TypeckResults::new(own.owner);
    let mut sig = tcx
        .fn_sig(id)
        .instantiate_identity()
        .skip_norm_wip()
        .no_bound_vars()
        .unwrap();
    let all = ty::GenericArgs::identity_for_item(tcx, id);
    let this = tcx.erase_and_anonymize_regions(sig.inputs()[0]);
    let ty::Adt(d, _) = this.kind() else {
        unreachable!()
    };
    let ty_at = |code: u32| {
        if code >> 31 != 0 {
            assert_eq!(code & 0x7fff_ffff, d.did().index.as_u32());
            this
        } else {
            all.type_at((code - 2) as usize)
        }
    };
    let receiver = ty_at(out[3]);
    let arg = ty_at(out[5]);
    let method = local(out[2]);
    assert_eq!(
        out[4],
        life(
            tcx.impl_trait_ref(tcx.parent(id.to_def_id()))
                .skip_binder()
                .args
        )
        .unwrap()
    );
    let region = tcx.lifetimes.re_erased;
    let args = tcx.mk_args(&[receiver.into(), region.into(), arg.into()]);
    let value = Ty::new_projection(
        tcx,
        ty::IsRigid::Yes,
        local(out[6]),
        [ty::GenericArg::from(arg), region.into()],
    );
    let (ret, _, _) = pair(sig.output()).unwrap();
    assert_eq!(
        (ret.did().krate.as_u32(), ret.did().index.as_u32()),
        (out[15], out[14])
    );
    let output = Ty::new_adt(tcx, ret, tcx.mk_args(&[value.into(), ty_at(out[7]).into()]));
    sig.inputs_and_output = tcx.mk_type_list_from_iter([receiver, arg, output].into_iter());
    result.liberated_fn_sigs_mut().insert(own, sig);
    for j in 0..2 {
        let p = &s.body.params[j];
        result
            .pat_binding_modes_mut()
            .insert(p.pat.hir_id, hir::BindingMode::NONE);
        for (k, node) in [p.hir_id, p.pat.hir_id, s.uses[j].hir_id]
            .into_iter()
            .enumerate()
        {
            result
                .node_types_mut()
                .insert(node, ty_at(out[8 + 3 * j + k]));
        }
    }
    for node in [s.body.value.hir_id, s.block.hir_id, s.call.hir_id] {
        result.node_types_mut().insert(node, output);
    }
    result
        .type_dependent_defs_mut()
        .insert(s.call.hir_id, Ok((DefKind::AssocFn, method)));
    result.node_args_mut().insert(s.call.hir_id, args);
    // Write back the obligations that MIR borrowck can revisit on a region error.
    let mut push = |c: ty::ClauseKind<'tcx>, span, code| {
        let predicate = tcx.mk_predicate(ty::Binder::dummy(ty::PredicateKind::Clause(c)));
        result
            .potentially_region_dependent_goals
            .insert((predicate, ObligationCause::new(span, id, code)));
    };
    let positive = |trait_id, params| {
        ty::ClauseKind::Trait(ty::TraitClause {
            trait_ref: ty::TraitRef::new_from_args(tcx, trait_id, params),
            polarity: ty::ClausePolarity::Positive,
        })
    };
    let sized = |t: Ty<'tcx>| {
        positive(
            tcx.lang_items().sized_trait().unwrap(),
            tcx.mk_args(&[t.into()]),
        )
    };
    let call = s.call.hir_id;
    let name = s.segment.ident.span;
    let wf = |t: Ty<'tcx>| ty::ClauseKind::WellFormed(t.into());
    let at = |hir_id| Cause::WellFormed(WellFormedLoc::HirId(hir_id));
    for (p, t) in s.body.params.iter().zip([receiver, arg]) {
        push(
            sized(t),
            p.ty_span,
            Cause::SizedArgumentType(Some(p.hir_id)),
        );
    }
    push(
        positive(
            tcx.parent(method),
            tcx.mk_args(&[receiver.into(), region.into()]),
        ),
        name,
        Cause::WhereClauseInExpr(method, rustc_span::DUMMY_SP, call, 1),
    );
    push(wf(receiver), s.call.span, at(call));
    push(wf(receiver), name, at(call));
    let ty::Alias(_, alias) = value.kind() else {
        unreachable!()
    };
    push(
        ty::ClauseKind::Projection(ty::ProjectionClause {
            projection_term: alias.into(),
            term: value.into(),
        }),
        name,
        Cause::Misc,
    );
    for (i, (clause, span)) in tcx
        .clauses_of(method)
        .instantiate_own(tcx, args)
        .enumerate()
    {
        let c = clause.skip_norm_wip().kind().no_bound_vars().unwrap();
        push(c, name, Cause::WhereClauseInExpr(method, span, call, 2 + i));
    }
    push(wf(arg), s.call.span, at(call));
    push(wf(arg), name, at(call));
    push(wf(output), name, at(call));
    push(wf(arg), s.uses[1].span, at(s.uses[1].hir_id));
    result
}
fn fingerprint<'tcx>(tcx: TyCtxt<'tcx>, r: &TypeckResults<'tcx>) -> rustc_hashes::Hash128 {
    tcx.with_stable_hashing_context(|mut cx| {
        let mut h = StableHasher::new();
        r.stable_hash(&mut cx, &mut h);
        h.finish()
    })
}
fn query<'tcx>(tcx: TyCtxt<'tcx>, id: LocalDefId) -> &'tcx TypeckResults<'tcx> {
    add(3, 1);
    let orig = BASE.get().unwrap();
    let Some(out) = CACHE
        .get()
        .and_then(|c| c.get(&id.local_def_index.as_u32()))
    else {
        add(12, 1);
        return orig(tcx, id);
    };
    let tick = Instant::now();
    let r = materialize(tcx, id, out);
    add(4, 1);
    add(8, tick.elapsed().as_nanos() as u64);
    if mode() == "audit" {
        let tick = Instant::now();
        add(12, 1);
        let stock = orig(tcx, id);
        add(9, tick.elapsed().as_nanos() as u64);
        let same = fingerprint(tcx, &r) == fingerprint(tcx, stock)
            && r.potentially_region_dependent_goals == stock.potentially_region_dependent_goals;
        if !same {
            let _guard = ty::print::with_no_trimmed_paths();
            for (k, v) in [("before", stock), ("after", &r)] {
                std::fs::write(path(k), format!("{v:#?}")).unwrap();
            }
            panic!("body result mismatch {id:?}");
        }
        add(5, 1);
    }
    tcx.arena.alloc(r)
}
struct Live;
impl rustc_driver::Callbacks for Live {
    fn config(&mut self, cfg: &mut rustc_interface::interface::Config) {
        rustc_driver::Callbacks::config(&mut rustc_driver::TimePassesCallbacks::default(), cfg);
        cfg.override_queries = Some(|_, p| {
            BASE.set(p.queries.typeck_root).unwrap();
            p.queries.typeck_root = query;
        });
    }

    fn after_expansion<'tcx>(
        &mut self,
        _: &rustc_interface::interface::Compiler,
        tcx: TyCtxt<'tcx>,
    ) -> rustc_driver::Compilation {
        // Publish the immutable table before rustc dispatches body queries.
        // A lazy first-query initializer races other type-checking threads.
        collect(tcx);
        rustc_driver::Compilation::Continue
    }
    fn after_analysis<'tcx>(
        &mut self,
        _: &rustc_interface::interface::Compiler,
        _: TyCtxt<'tcx>,
    ) -> rustc_driver::Compilation {
        let n = CACHE.get().unwrap().len() as u64;
        assert_eq!(STATS[4].load(Relaxed), n, "incomplete body substitution");
        assert_eq!(
            STATS[5].load(Relaxed),
            if mode() == "audit" { n } else { 0 }
        );
        rustc_driver::Compilation::Continue
    }
}
fn collect(tcx: TyCtxt<'_>) {
    let tick = Instant::now();
    let mut packet = Packet::default();
    for id in tcx.hir_body_owners() {
        packet.encode(tcx, id);
    }
    add(6, tick.elapsed().as_nanos() as u64);
    let results = packet.run();
    let mut defs = std::collections::BTreeSet::new();
    for out in results.values() {
        defs.insert(out[3]);
    }
    add(10, defs.len() as u64);
    CACHE.set(results).unwrap();
}
fn path(ext: &str) -> std::path::PathBuf {
    std::path::PathBuf::from(std::env::var_os("LIVE_STATS").unwrap())
        .join(format!("{}.{ext}", std::process::id()))
}
fn main() -> std::process::ExitCode {
    let sysroot = std::env::var("LIVE_CARGO_SYSROOT").unwrap();
    let mut args = std::env::args().skip(1).collect::<Vec<_>>();
    assert_eq!(args[0], format!("{sysroot}/bin/rustc"));
    args.extend(["--sysroot".into(), sysroot]);
    let name = args
        .windows(2)
        .find(|a| a[0] == "--crate-name")
        .map_or("probe", |a| &a[1]);
    MODE.set(std::env::var("LIVE_MODE").unwrap()).unwrap();
    assert!(matches!(mode(), "cpu" | "audit" | "gpu"));
    if mode() != "cpu" {
        unsafe { live_start() }
    }
    let status =
        rustc_driver::catch_with_exit_code(|| rustc_driver::compiler_entrypoint(&args, &mut Live));
    if mode() != "cpu" {
        add(11, unsafe { live_stop() })
    }
    if let Some(results) = CACHE.get()
        && !results.is_empty()
    {
        std::fs::write(
            path("answers"),
            format!("{:?}", results.values().collect::<Vec<_>>()),
        )
        .unwrap();
    }
    let values = STATS.each_ref().map(|n| n.load(Relaxed));
    std::fs::write(path("body"), format!("{} {name} {values:?}", mode())).unwrap();
    status
}
