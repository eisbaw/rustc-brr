// Compiled in rustc_borrowck::type_check. No stored type pointer crosses
// the process boundary. Locations and diagnostic categories stay local.
use super::{
    ConstraintCategory, Locations, OutlivesConstraintSet, Ty, TyCtxt, TypeChecker, TypeTest,
    UniversalRegions, ty,
};
use rustc_attr_ir::lang_items::LangItem;
use rustc_infer::infer::region_constraints::VerifyBound;
fn same_bound<'tcx>(a: &VerifyBound<'tcx>, b: &VerifyBound<'tcx>) -> bool {
    use VerifyBound::*;
    match (a, b) {
        (IfEq(x), IfEq(y)) => {
            x.bound_vars() == y.bound_vars()
                && x.skip_binder().ty == y.skip_binder().ty
                && x.skip_binder().bound == y.skip_binder().bound
        }
        (OutlivedBy(x), OutlivedBy(y)) => x == y,
        (IsEmpty, IsEmpty) => true,
        (AnyBound(x), AnyBound(y)) | (AllBounds(x), AllBounds(y)) => {
            x.len() == y.len() && x.iter().zip(y).all(|(a, b)| same_bound(a, b))
        }
        _ => false,
    }
}
use rustc_middle::ty::CallerBoundsIterator;
use std::{
    mem,
    sync::atomic::{AtomicU64, Ordering::Relaxed},
    time::Instant,
};

unsafe extern "C" {
    fn live_submit(data: *mut u32);
}
const NONE: u32 = u32::MAX;
const OUTPUT: usize = 37;
static METRICS: [AtomicU64; 19] = [const { AtomicU64::new(0) }; 19];
pub(crate) fn finish() -> u64 {
    let values = METRICS.each_ref().map(|n| n.load(Relaxed));
    let out = std::path::PathBuf::from(std::env::var_os("LIVE_STATS").unwrap())
        .join(format!("{}.goals", std::process::id()));
    std::fs::write(out, format!("{values:?}\n")).unwrap();
    values[8]
}

fn sized(tcx: TyCtxt<'_>, tr: ty::TraitClause<'_>) -> u32 {
    match tcx.as_lang_item(tr.def_id()) {
        Some(LangItem::Sized) => 6,
        Some(LangItem::MetaSized) => 4,
        _ => 0,
    }
}
fn arguments<'tcx>(args: ty::GenericArgs<'tcx>) -> Option<(u32, Option<ty::Region<'tcx>>)> {
    let ty::Param(p) = args.type_at(0).kind() else {
        return None;
    };
    match args.len() {
        1 => Some((p.index, None)),
        2 => {
            if let ty::GenericArgKind::Lifetime(r) = args[1].kind() {
                Some((p.index, Some(r)))
            } else {
                None
            }
        }
        _ => None,
    }
}

struct Pending<'tcx> {
    before_edges: usize,
    before_tests: usize,
    p: ty::Predicate<'tcx>,
    locations: Locations,
    category: ConstraintCategory<'tcx>,
    range: [u32; 3],
    trait_goal: bool,
    alias: bool,
    refs: bool,
    oracle: Option<(OutlivesConstraintSet<'tcx>, Vec<TypeTest<'tcx>>, u64)>,
}

#[derive(Default)]
pub(super) struct Queue<'tcx> {
    types: Vec<Ty<'tcx>>,
    facts: Vec<[u32; 5]>,
    equalities: Vec<rustc_hir::def_id::DefId>,
    nodes: Vec<[u32; 6]>,
    pending: Vec<Pending<'tcx>>,
    metrics: [u64; 19],
    initialized: bool,
}
impl<'tcx> Queue<'tcx> {
    fn environment(
        &mut self,
        tcx: TyCtxt<'tcx>,
        env: ty::ParamEnv<'tcx>,
        regions: &UniversalRegions<'tcx>,
    ) {
        if self.initialized {
            return;
        }
        self.initialized = true;
        for c in env.caller_bounds().all_clauses(tcx).iter() {
            if let ty::ClauseKind::Projection(proj) = c.skip_binder() {
                self.equalities.push(proj.def_id());
            }
            if let Some(ty::ClauseKind::Trait(tr)) = c.no_bound_vars()
                && tr.polarity == ty::ClausePolarity::Positive
                && let Some((param, r)) = arguments(tr.trait_ref.args)
            {
                let id = tr.def_id();
                self.facts.push([
                    param,
                    id.krate.as_u32(),
                    id.index.as_u32(),
                    r.map_or(NONE, |r| regions.to_region_vid(r).as_u32()),
                    sized(tcx, tr),
                ]);
            }
        }
    }

    fn witness(
        &mut self,
        id: rustc_hir::def_id::DefId,
        args: ty::GenericArgs<'tcx>,
        alias: bool,
        bits: u32,
    ) -> Option<()> {
        let (param, r) = arguments(args)?;
        let region = match r {
            None => NONE,
            Some(r) => {
                if let ty::ReVar(v) = r.kind() {
                    v.as_u32()
                } else {
                    return None;
                }
            }
        };
        self.nodes.push([
            if alias { 5 } else { 4 },
            param,
            id.krate.as_u32(),
            id.index.as_u32(),
            region,
            bits,
        ]);
        Some(())
    }

    fn tree(
        &mut self,
        tcx: TyCtxt<'tcx>,
        t: Ty<'tcx>,
        depth: usize,
        under_ref: bool,
    ) -> Option<()> {
        if depth > 16 {
            return None;
        }
        let node = match t.kind() {
            ty::Bool | ty::Uint(_) | ty::Int(_) | ty::Float(_) | ty::Char | ty::Never => {
                [1, 0, 0, 0, 0, 0]
            }
            ty::Str => [2, 0, 0, 0, 0, 0],
            ty::Param(p) => [3, p.index, 0, 0, 0, 0],
            ty::Ref(r, u, _) if !under_ref && matches!(u.kind(), ty::Ref(..)) => {
                let ty::ReVar(outer) = r.kind() else {
                    return None;
                };
                let ty::Ref(inner, v, _) = u.kind() else {
                    unreachable!()
                };
                let ty::ReVar(inner) = inner.kind() else {
                    return None;
                };
                if matches!(v.kind(), ty::Ref(..)) {
                    return None;
                }
                let begin = self.nodes.len();
                self.tree(tcx, u, depth + 1, false)?;
                // Avoid reordering equality edges with this outer borrow.
                if self.nodes[begin..]
                    .iter()
                    .any(|n| n[0] == 5 && n[4] != NONE)
                {
                    return None;
                }
                [12, inner.as_u32(), outer.as_u32(), 0, 0, 0]
            }
            ty::Ref(r, u, _) if !under_ref => {
                let ty::ReVar(vid) = r.kind() else {
                    return None;
                };
                self.tree(tcx, u, depth + 1, true)?;
                self.types.push(u);
                [6, (self.types.len() - 1) as u32, vid.as_u32(), 0, 0, 0]
            }
            ty::Tuple(args) if args.len() <= 16 => {
                for (i, u) in args.iter().enumerate() {
                    self.tree(tcx, u, depth + 1, under_ref)?;
                    if i + 1 < args.len() {
                        self.nodes.push([7, 3, 0, 0, 0, 0]);
                    }
                }
                [9, args.len() as u32, 0, 0, 0, 0]
            }
            ty::Adt(def, args) if args.len() <= 16 => {
                let clauses = tcx.clauses_of(def.did());
                if clauses.parent.is_some()
                    || def
                        .sizedness_constraint(tcx, ty::SizedTraitKind::Sized)
                        .is_some()
                {
                    return None;
                }
                let mut requirements = [1; 16];
                for (c, _) in clauses.instantiate_own_identity() {
                    let ty::ClauseKind::Trait(tr) = c.skip_norm_wip().kind().no_bound_vars()?
                    else {
                        return None;
                    };
                    let ty::Param(p) = tr.self_ty().kind() else {
                        return None;
                    };
                    let need = sized(tcx, tr);
                    if need == 0 || tr.polarity != ty::ClausePolarity::Positive {
                        return None;
                    }
                    *requirements.get_mut(p.index as usize)? |= need;
                }
                for (i, arg) in args.iter().enumerate() {
                    let ty::GenericArgKind::Type(u) = arg.kind() else {
                        return None;
                    };
                    self.tree(tcx, u, depth + 1, under_ref)?;
                    self.nodes.push([7, requirements[i], 0, 0, 0, 0]);
                }
                [8, args.len() as u32, 0, 0, 0, 0]
            }
            ty::Alias(
                rigid,
                ty::AliasTy {
                    kind: ty::Projection { def_id },
                    args,
                    ..
                },
            ) => {
                // Only inherited nominal obligations. Explicit equalities,
                // GAT parameters and extra where-clauses require normalization.
                let owner = tcx.parent(def_id);
                if self.equalities.contains(&def_id)
                    || (under_ref && rigid != ty::IsRigid::Yes)
                    || tcx.generics_of(owner).count() != args.len()
                    || tcx
                        .clauses_of(def_id)
                        .instantiate_own_identity()
                        .next()
                        .is_some()
                {
                    return None;
                }
                let mut bits = 0;
                for bound in tcx
                    .item_bounds(def_id)
                    .instantiate_identity()
                    .skip_norm_wip()
                {
                    if let Some(tr) = bound.as_trait_clause().and_then(|b| b.no_bound_vars())
                        && tr.polarity == ty::ClausePolarity::Positive
                        && let ty::Alias(
                            _,
                            ty::AliasTy {
                                kind: ty::Projection { def_id: did },
                                ..
                            },
                        ) = tr.self_ty().kind()
                        && did == def_id
                    {
                        bits |= sized(tcx, tr)
                    }
                }
                return self.witness(owner, args, true, bits);
            }
            _ => return None,
        };
        self.nodes.push(node);
        Some(())
    }

    fn encode(&mut self, tcx: TyCtxt<'tcx>, p: ty::Predicate<'tcx>) -> Option<u32> {
        match p.kind().no_bound_vars()? {
            ty::PredicateKind::Clause(ty::ClauseKind::WellFormed(term)) => {
                self.tree(tcx, term.as_type()?, 0, false)?;
                Some(1)
            }
            ty::PredicateKind::Clause(ty::ClauseKind::Trait(tr))
                if tr.polarity == ty::ClausePolarity::Positive =>
            {
                let t = tr.self_ty();
                let requirement = sized(tcx, tr);
                if requirement != 0 {
                    // The marker on a reference never requires a lifetime proof.
                    if matches!(t.kind(), ty::Ref(..) | ty::RawPtr(..)) {
                        self.nodes.push([11, 0, 0, 0, 0, 0]);
                    } else if matches!(t.kind(), ty::Alias(ty::IsRigid::Yes, _)) {
                        self.tree(tcx, t, 0, false)?;
                    } else {
                        return None;
                    }
                    return Some(requirement);
                }
                if matches!(t.kind(), ty::Param(_)) {
                    self.witness(tr.def_id(), tr.trait_ref.args, false, 0)?;
                } else {
                    let which = match tcx.as_lang_item(tr.def_id()) {
                        Some(LangItem::Copy) => 1,
                        Some(LangItem::Clone) => 2,
                        _ => return None,
                    };
                    let shape = match t.kind() {
                        ty::Bool | ty::Char | ty::Float(_) | ty::Uint(_) | ty::Int(_) => 1,
                        ty::Ref(_, _, m) if !m.is_mut() => 2,
                        ty::RawPtr(..) => 3,
                        _ => return None,
                    };
                    self.nodes.push([10, shape, which, 0, 0, 0]);
                }
                Some(1)
            }
            _ => None,
        }
    }
}

impl<'a, 'tcx> TypeChecker<'a, 'tcx> {
    pub(super) fn schedule(
        &mut self,
        p: ty::Predicate<'tcx>,
        locations: Locations,
        category: ConstraintCategory<'tcx>,
    ) -> bool {
        let Some(q) = self.goals.as_mut() else {
            return false;
        };
        let tcx = self.infcx.tcx;
        q.environment(tcx, self.infcx.param_env, self.universal_regions);
        let start = q.nodes.len();
        let types = q.types.len();
        let Some(need) = q.encode(tcx, p) else {
            q.nodes.truncate(start);
            q.types.truncate(types);
            return false;
        };
        let mut job = Pending {
            p,
            locations,
            category,
            before_edges: self.constraints.outlives_constraints.outlives().len(),
            before_tests: self.constraints.type_tests.len(),
            range: [start as u32, q.nodes.len() as u32, need],
            trait_goal: q.nodes[start..].iter().any(|n| n[0] == 4),
            alias: q.nodes[start..].iter().any(|n| n[0] == 5),
            refs: q.types.len() != types,
            oracle: None,
        };
        if self.proofs.as_ref().unwrap().audit() {
            let edges = mem::take(&mut self.constraints.outlives_constraints);
            let tests = mem::take(&mut self.constraints.type_tests);
            let ns = self.original_goal(&job);
            job.oracle = Some((
                mem::replace(&mut self.constraints.outlives_constraints, edges),
                mem::replace(&mut self.constraints.type_tests, tests),
                ns,
            ));
        }
        self.goals.as_mut().unwrap().pending.push(job);
        true
    }

    fn original_goal(&mut self, job: &Pending<'tcx>) -> u64 {
        let n = self.infcx.num_region_vars();
        let universe = self.infcx.universe();
        let tick = Instant::now();
        self.fully_perform_op(
            job.locations,
            job.category,
            self.infcx.param_env.and(
                rustc_trait_selection::traits::query::type_op::prove_predicate::ProvePredicate {
                    predicate: job.p,
                },
            ),
        )
        .expect("reference goal");
        let ns = tick.elapsed().as_nanos() as u64;
        assert_eq!(n, self.infcx.num_region_vars(), "{:?}", job.p);
        assert_eq!(universe, self.infcx.universe());
        ns
    }

    pub(super) fn resolve(&mut self) {
        let Some(mut q) = self.goals.take() else {
            return;
        };
        let m = &mut q.metrics;
        let count = q.pending.len();
        if count > 0 {
            let base = 4 + 5 * q.facts.len() + 3 * count;
            let inputs = base + 6 * q.nodes.len();
            let total = inputs + count * OUTPUT;
            assert!(total <= 32 * 1024 * 1024);
            let mut data = Vec::with_capacity(total);
            data.extend([
                inputs as u32,
                (count * OUTPUT) as u32,
                count as u32,
                q.facts.len() as u32,
            ]);
            for f in q.facts {
                data.extend(f)
            }
            for j in &q.pending {
                data.extend([
                    base as u32 + 6 * j.range[0],
                    base as u32 + 6 * j.range[1],
                    j.range[2],
                ]);
            }
            for n in q.nodes {
                data.extend(n)
            }
            data.resize(total, NONE);
            let tick = Instant::now();
            unsafe { live_submit(data.as_mut_ptr()) }
            m[9] = tick.elapsed().as_nanos() as u64;
            m[0] = count as u64;
            m[7] = 1;
            m[8] = count.div_ceil(128).min(8) as u64;
            let old_edges = mem::take(&mut self.constraints.outlives_constraints);
            let old_tests = mem::take(&mut self.constraints.type_tests);
            let mut ei = old_edges.outlives().iter().copied();
            let mut ti = old_tests.into_iter();
            let (mut e, mut t) = (0, 0);
            for (job, out) in q
                .pending
                .into_iter()
                .zip(data[inputs..].chunks_exact(OUTPUT))
            {
                while e < job.before_edges {
                    self.constraints
                        .outlives_constraints
                        .push(ei.next().unwrap());
                    e += 1;
                }
                while t < job.before_tests {
                    self.constraints.type_tests.push(ti.next().unwrap());
                    t += 1;
                }
                assert!(out[0] <= 13);
                if out[0] == 0 {
                    if let Some((edges, tests, ns)) = job.oracle {
                        for &edge in edges.outlives().iter() {
                            self.constraints.outlives_constraints.push(edge)
                        }
                        self.constraints.type_tests.extend(tests);
                        m[12] += ns;
                    } else {
                        self.original_goal(&job);
                    }
                    continue;
                }
                let first = self.constraints.outlives_constraints.outlives().len();
                let test = self.constraints.type_tests.len();
                let tcx = self.infcx.tcx;
                for edge in out[1..1 + 3 * (out[0] - 1) as usize].chunks_exact(3) {
                    let region = |id: u32| {
                        assert!((id as usize) < self.infcx.num_region_vars());
                        ty::Region::new_var(tcx, ty::RegionVid::from_usize(id as usize))
                    };
                    let subject = match edge[0] {
                        1 => ty::GenericArg::from(region(edge[1])),
                        2 => ty::GenericArg::from(q.types[edge[1] as usize]),
                        _ => panic!(),
                    };
                    let mut converter = super::constraint_conversion::ConstraintConversion::new(
                        self.infcx,
                        self.universal_regions,
                        self.region_bound_pairs,
                        self.known_type_outlives_obligations,
                        job.locations,
                        job.locations.span(self.body),
                        job.category,
                        self.constraints,
                    );
                    converter.convert(
                        ty::OutlivesClause(subject, region(edge[2])),
                        ConstraintCategory::BoringNoLocation,
                        &Default::default(),
                    );
                }
                let edges = self.constraints.outlives_constraints.outlives();
                let tests = &self.constraints.type_tests[test..];
                m[1] += 1;
                m[2] += job.alias as u64;
                m[3] += job.trait_goal as u64;
                m[4] += job.refs as u64;
                m[5] += (edges.len() - first) as u64;
                m[6] += tests.len() as u64;
                m[15] += job.alias as u64 * (edges.len() - first) as u64;
                m[16] += job.trait_goal as u64 * (edges.len() - first) as u64;
                m[17] += job.alias as u64 * tests.len() as u64;
                m[18] += job.refs as u64 * tests.len() as u64;
                if let Some((expected, expected_tests, ns)) = job.oracle {
                    assert!(
                        edges.iter().skip(first).eq(expected.outlives().iter()),
                        "edges {:?} expected {:?} got {:?}",
                        job.p,
                        expected,
                        edges.iter().skip(first).collect::<Vec<_>>()
                    );
                    assert_eq!(
                        tests.len(),
                        expected_tests.len(),
                        "tests {:?} expected {:?} got {:?}",
                        job.p,
                        expected_tests,
                        tests
                    );
                    for (x, y) in tests.iter().zip(&expected_tests) {
                        assert!(
                            x.locations == y.locations
                                && x.lower_bound == y.lower_bound
                                && x.span == y.span
                                && x.generic_kind == y.generic_kind
                                && same_bound(&x.verify_bound, &y.verify_bound),
                            "bound mismatch {:?} expected {:?} got {:?}",
                            job.p,
                            y,
                            x
                        );
                    }
                    m[10] += 1;
                    m[11] += ns;
                    m[12] += ns;
                }
            }
            for edge in ei {
                self.constraints.outlives_constraints.push(edge)
            }
            self.constraints.type_tests.extend(ti);
        }
        for (total, v) in METRICS.iter().zip(q.metrics) {
            total.fetch_add(v, Relaxed);
        }
    }
}

pub(super) fn charge(ns: u64, pure: bool) {
    METRICS[12].fetch_add(ns, Relaxed);
    METRICS[13].fetch_add(pure as u64 * ns, Relaxed);
    METRICS[14].fetch_add(1, Relaxed);
}
