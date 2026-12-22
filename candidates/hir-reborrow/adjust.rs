// Compiled inside rustc_hir_typeck. Only callers with no new type-variable
// bindings or trait obligations may wait for the other calls in a root.
use crate::FnCtxt;
use rustc_data_structures::fx::FxHashMap;
use rustc_hir::{self as hir, Expr};
use rustc_middle::ty::adjustment::{
    Adjust, Adjustment, AllowTwoPhase, AutoBorrow, AutoBorrowMutability, DerefAdjustKind,
};
use rustc_middle::ty::{self, Ty, TypeVisitableExt};
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
use std::time::Instant;

unsafe extern "C" {
    fn live_submit(data: *mut u32);
}
static ROLE: AtomicU64 = AtomicU64::new(0);
static STATS: [AtomicU64; 12] = [const { AtomicU64::new(0) }; 12];
pub fn begin(mode: &str) {
    let role = match mode {
        "cpu" => 1,
        "hir" | "gpu" => 2,
        "audit" => 3,
        _ => panic!(),
    };
    assert_eq!(ROLE.swap(role, Relaxed), 0);
}
pub fn finish() -> u64 {
    let v = STATS.each_ref().map(|n| n.load(Relaxed));
    let role = ROLE.swap(0, Relaxed);
    assert_eq!(v[1], v[2] + v[3] + v[4] + v[5]);
    assert_eq!(v[9], if role == 3 { v[1] } else { 0 });
    assert_eq!(v[11], if role == 1 { v[1] } else { 0 });
    let path = std::path::PathBuf::from(std::env::var_os("LIVE_STATS").unwrap())
        .join(format!("{}.adjust", std::process::id()));
    std::fs::write(path, format!("{v:?}\n")).unwrap();
    v[7]
}

struct Job<'tcx> {
    expr: &'tcx Expr<'tcx>,
    source: Ty<'tcx>,
    target: Ty<'tcx>,
    expected: Option<Vec<Adjustment<'tcx>>>,
}
#[derive(Default)]
pub(crate) struct Batch<'tcx> {
    jobs: Vec<Job<'tcx>>,
    calls: u64,
    original_ns: u64,
}
fn index<T: Eq + std::hash::Hash>(map: &mut FxHashMap<T, u32>, key: T) -> u32 {
    let next = map.len() as u32;
    *map.entry(key).or_insert(next)
}
fn same<'tcx>(a: &Adjustment<'tcx>, b: &Adjustment<'tcx>) -> bool {
    a.target == b.target
        && match (&a.kind, &b.kind) {
            (Adjust::Deref(DerefAdjustKind::Builtin), Adjust::Deref(DerefAdjustKind::Builtin)) => {
                true
            }
            (Adjust::Borrow(AutoBorrow::Ref(x)), Adjust::Borrow(AutoBorrow::Ref(y))) => x == y,
            _ => false,
        }
}
fn host(j: &[u32]) -> u32 {
    match (j[0] == j[1], j[2], j[3], j[4] == j[5], j[6]) {
        (true, 0, 0, true, 0 | 1) => 1,
        (true, 0 | 1, 0, _, 0 | 1) => 2,
        (true, 1, 1, _, 0) => 3,
        (true, 1, 1, _, 1) => 4,
        _ => 0,
    }
}
impl<'a, 'tcx> FnCtxt<'a, 'tcx> {
    pub(crate) fn defer_argument(&self, expr: &'tcx Expr<'tcx>, a: Ty<'tcx>, b: Ty<'tcx>) -> bool {
        self.reborrows.borrow_mut().calls += 1;
        // Only plain argument places can be detached without deferring overloaded
        // DerefMut/IndexMut, composition of adjustments, or changes to inference.
        let place = match expr.kind {
            hir::ExprKind::AddrOf(hir::BorrowKind::Ref, _, inner) => inner,
            _ => expr,
        };
        if !matches!(place.kind,hir::ExprKind::Path(hir::QPath::Resolved(_,path)) if matches!(path.res,hir::def::Res::Local(_)))
            || self
                .typeck_results
                .borrow()
                .adjustments()
                .contains_key(expr.hir_id)
            || self.tcx.features().reborrow()
            || self.infcx.tainted_by_errors().is_some()
        {
            return false;
        }
        let a = self.shallow_resolve(a);
        let (ty::Ref(_, x, m), ty::Ref(_, y, n)) = (a.kind(), b.kind()) else {
            return false;
        };
        if x != y
            || (m.is_not() && n.is_mut())
            || x.has_non_region_infer()
            || x.has_aliases()
            || x.references_error()
            || x.has_escaping_bound_vars()
        {
            return false;
        }
        if !matches!(
            x.kind(),
            ty::Bool
                | ty::Char
                | ty::Int(_)
                | ty::Uint(_)
                | ty::Float(_)
                | ty::Str
                | ty::Adt(..)
                | ty::Slice(_)
                | ty::Tuple(_)
                | ty::Array(..)
        ) {
            return false;
        }
        let expected = if ROLE.load(Relaxed) == 3 {
            let tick = Instant::now();
            let result = self.reference_adjustments(expr, a, b);
            self.reborrows.borrow_mut().original_ns += tick.elapsed().as_nanos() as u64;
            Some(result)
        } else {
            None
        };
        self.reborrows.borrow_mut().jobs.push(Job {
            expr,
            source: a,
            target: b,
            expected,
        });
        true
    }
    pub(crate) fn resolve_arguments(&self) {
        let batch = self.reborrows.take();
        let n = batch.jobs.len();
        STATS[0].fetch_add(batch.calls, Relaxed);
        if n == 0 {
            return;
        }
        let role = ROLE.load(Relaxed);
        let mut types = FxHashMap::default();
        let mut regions = FxHashMap::default();
        // Check a forbidden mutability change, a type mismatch and a
        // one-phase borrow. The queue poisons every result before dispatch.
        let count = n + 3;
        let inputs = 4 + count * 7;
        assert!(inputs + count * 2 <= 32 * 1024 * 1024);
        let mut data = Vec::with_capacity(inputs + count * 2);
        data.extend([inputs as u32, (count * 2) as u32, count as u32, 0xffff_fffe]);
        for job in &batch.jobs {
            let (ty::Ref(r, x, m), ty::Ref(s, y, n)) = (job.source.kind(), job.target.kind())
            else {
                unreachable!()
            };
            data.extend([
                index(&mut types, x),
                index(&mut types, y),
                m.is_mut() as u32,
                n.is_mut() as u32,
                index(&mut regions, r),
                index(&mut regions, s),
                1,
            ]);
        }
        data.extend([
            1, 1, 0, 1, 1, 1, 1, 1, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0,
        ]);
        data.resize(inputs + count * 2, u32::MAX);
        let tick = Instant::now();
        if role == 1 {
            for i in 0..count {
                data[inputs + 2 * i] = i as u32;
                data[inputs + 2 * i + 1] = host(&data[4 + 7 * i..][..7]);
            }
        } else {
            unsafe { live_submit(data.as_mut_ptr()) }
        }
        let mut v = [0u64; 12];
        v[1] = n as u64;
        v[6] = 1;
        v[7] = if role == 1 {
            0
        } else {
            count.div_ceil(128).min(8) as u64
        };
        v[8] = tick.elapsed().as_nanos() as u64;
        v[10] = batch.original_ns;
        v[11] = if role == 1 { n as u64 } else { 0 };
        assert_eq!(
            &data[inputs + 2 * n..],
            &[n as u32, 0, n as u32 + 1, 0, n as u32 + 2, 3]
        );
        for (i, job) in batch.jobs.into_iter().enumerate() {
            let out = &data[inputs + 2 * i..][..2];
            assert_eq!(out[0], i as u32);
            let action = out[1];
            let mut adj = Vec::new();
            if action != 1 {
                let ty::Ref(_, pointee, _) = job.source.kind() else {
                    unreachable!()
                };
                let borrow = match action {
                    2 => AutoBorrowMutability::Not,
                    3 | 4 => AutoBorrowMutability::Mut {
                        allow_two_phase_borrow: if action == 4 {
                            AllowTwoPhase::Yes
                        } else {
                            AllowTwoPhase::No
                        },
                    },
                    _ => panic!("invalid GPU adjustment"),
                };
                adj.push(Adjustment {
                    kind: Adjust::Deref(DerefAdjustKind::Builtin),
                    target: pointee,
                });
                adj.push(Adjustment {
                    kind: Adjust::Borrow(AutoBorrow::Ref(borrow)),
                    target: job.target,
                });
            }
            v[1 + action as usize] += 1;
            if let Some(expected) = job.expected {
                assert!(
                    expected.len() == adj.len()
                        && expected.iter().zip(&adj).all(|(a, b)| same(a, b)),
                    "{:?} {:?} expected {:?}, got {:?}",
                    job.source,
                    job.target,
                    expected,
                    adj
                );
                v[9] += 1;
            }
            assert!(
                !self
                    .typeck_results
                    .borrow()
                    .adjustments()
                    .contains_key(job.expr.hir_id)
            );
            self.apply_adjustments(job.expr, adj);
        }
        for (c, n) in STATS.iter().zip(v) {
            c.fetch_add(n, Relaxed);
        }
    }
}
