// This module is compiled inside rustc_borrowck::type_check. Only replayable
// structural relations can be deferred. Inference, binders and trait goals
// can change the next query and must use the original provider immediately.
use super::{
    ConstraintCategory, FxIndexSet, Locations, OutlivesConstraint, OutlivesConstraintSet, Ty,
    TyCtxt, TypeChecker, ty,
};
use std::mem;
use std::sync::atomic::{AtomicU64, AtomicUsize, Ordering::Relaxed};

unsafe extern "C" {
    fn live_start();
    fn live_stop() -> u64;
    fn live_submit(data: *mut u32);
}

static MODE: AtomicUsize = AtomicUsize::new(0);
static GROUPS: AtomicU64 = AtomicU64::new(0);
static REFERENCE_NS: AtomicU64 = AtomicU64::new(0);
static VISIT_NS: AtomicU64 = AtomicU64::new(0);
static CALLS: AtomicU64 = AtomicU64::new(0);
static HOST: AtomicU64 = AtomicU64::new(0);
static DEVICE: AtomicU64 = AtomicU64::new(0);
static DISTINCT: AtomicU64 = AtomicU64::new(0);
static EDGES: AtomicU64 = AtomicU64::new(0);
static AUDITED: AtomicU64 = AtomicU64::new(0);
static BATCHES: AtomicU64 = AtomicU64::new(0);

pub fn begin(mode: &str) {
    let m = match mode {
        "cpu" => 1,
        "gpu" => 2,
        "audit" => 3,
        _ => panic!(),
    };
    assert_eq!(MODE.swap(m, Relaxed), 0);
    if m != 1 {
        unsafe { live_start() }
    }
}
pub fn finish() {
    let mode = MODE.swap(0, Relaxed);
    let groups = if mode == 1 { 0 } else { unsafe { live_stop() } };
    assert_eq!(groups, GROUPS.load(Relaxed));
    assert_eq!(
        CALLS.load(Relaxed),
        HOST.load(Relaxed) + DEVICE.load(Relaxed)
    );
    assert_eq!(
        AUDITED.load(Relaxed),
        if mode == 3 { DEVICE.load(Relaxed) } else { 0 }
    );
}
pub fn metrics() -> [u64; 10] {
    [
        &GROUPS,
        &VISIT_NS,
        &CALLS,
        &HOST,
        &DEVICE,
        &DISTINCT,
        &EDGES,
        &AUDITED,
        &BATCHES,
        &REFERENCE_NS,
    ]
    .map(|n| n.load(Relaxed))
}
pub(super) fn elapsed(start: std::time::Instant) {
    VISIT_NS.fetch_add(start.elapsed().as_nanos() as u64, Relaxed);
}

fn code(v: ty::Variance) -> u32 {
    match v {
        ty::Covariant => 0,
        ty::Contravariant => 1,
        ty::Invariant => 2,
        ty::Bivariant => 3,
    }
}

type Info<'tcx> = ty::VarianceDiagInfo<TyCtxt<'tcx>>;
#[derive(Default)]
struct Trees<'tcx> {
    words: Vec<u32>,
    types: FxIndexSet<Ty<'tcx>>,
    info: Vec<Info<'tcx>>,
    regions: u32,
}

impl<'tcx> Trees<'tcx> {
    fn region(&mut self, r: ty::Region<'tcx>, depth: u32, variance: u32, diag: u32) -> Option<()> {
        let ty::ReVar(vid) = r.kind() else {
            return None;
        };
        if depth > 32 {
            return None;
        }
        self.words
            .extend([0, vid.index() as u32, 0, 8, depth, variance, diag, 0]);
        self.regions += 1;
        Some(())
    }
    fn invariant(&mut self, t: Ty<'tcx>, i: usize) -> u32 {
        self.info.push(Info::Invariant {
            ty: t,
            param_index: i as u32,
        });
        self.info.len() as u32
    }
    // Serialize operands separately. The device decides equality, structural
    // compatibility, composed variance and ordered outlives obligations.
    fn pack(
        &mut self,
        tcx: TyCtxt<'tcx>,
        t: Ty<'tcx>,
        depth: u32,
        variance: u32,
        diag: u32,
    ) -> Option<()> {
        if depth > 32 || self.words.len() > 8_000_000 {
            return None;
        }
        let id = self.types.insert_full(t).0 as u32;
        let start = self.words.len();
        self.words.extend([0, 0, id, 0, depth, variance, diag, 0]);
        let d = depth + 1;
        let (tag, key, extra) = match t.kind() {
            ty::Bool | ty::Uint(_) | ty::Int(_) | ty::Float(_) | ty::Char | ty::Never | ty::Str => {
                (1, id, 0)
            }
            ty::Param(p) => (2, p.index, 0),
            ty::Slice(u) => {
                self.pack(tcx, u, d, 0, 0)?;
                (3, 0, 0)
            }
            ty::Tuple(args) => {
                for u in args.iter() {
                    self.pack(tcx, u, d, 0, 0)?;
                }
                (4, args.len() as u32, 0)
            }
            ty::Ref(_, u, m) | ty::RawPtr(u, m) => {
                let tag = if let ty::Ref(r, _, _) = t.kind() {
                    self.region(r, d, 0, 0)?;
                    5
                } else {
                    6
                };
                let (v, i) = if m.is_mut() {
                    (2, self.invariant(t, 0))
                } else {
                    (0, 0)
                };
                self.pack(tcx, u, d, v, i)?;
                (tag, v, 0)
            }
            ty::Adt(def, args) => {
                let did = def.did();
                let variances = tcx.variances_of(did);
                if variances.len() != args.len() {
                    return None;
                }
                for (i, arg) in args.iter().enumerate() {
                    let v = code(variances[i]) | 4;
                    let info = if v == 6 { self.invariant(t, i) } else { 0 };
                    match arg.kind() {
                        ty::GenericArgKind::Lifetime(r) => self.region(r, d, v, info)?,
                        ty::GenericArgKind::Type(u) => self.pack(tcx, u, d, v, info)?,
                        _ => return None,
                    }
                }
                (7, did.krate.as_u32(), did.index.as_u32())
            }
            _ => return None,
        };
        self.words[start] = tag;
        self.words[start + 1] = key;
        self.words[start + 3] = (self.words.len() - start) as u32;
        self.words[start + 7] = extra;
        Some(())
    }
}

struct Pending<'tcx> {
    offset: usize,
    category: ConstraintCategory<'tcx>,
    locations: Locations,
    reference: Option<OutlivesConstraintSet<'tcx>>,
    job: [u32; 6],
}

#[derive(Default)]
pub(super) struct Batch<'tcx> {
    trees: Trees<'tcx>,
    pending: Vec<Pending<'tcx>>,
    outputs: u32,
    mode: usize,
    calls: u64,
    host: u64,
}

impl<'tcx> Batch<'tcx> {
    pub(super) fn start() -> Self {
        let mode = MODE.load(Relaxed);
        assert!(mode > 0);
        Self {
            mode,
            ..Self::default()
        }
    }
    fn queue(
        &mut self,
        tcx: TyCtxt<'tcx>,
        a: Ty<'tcx>,
        b: Ty<'tcx>,
        v: ty::Variance,
        offset: usize,
        locations: Locations,
        category: ConstraintCategory<'tcx>,
    ) -> bool {
        self.calls += 1;
        if self.mode != 1 {
            let t = &mut self.trees;
            let left = t.words.len();
            let regions = t.regions;
            if t.pack(tcx, a, 0, 0, 0).is_some() {
                let right = t.words.len();
                let limit = 2 * (t.regions - regions);
                if t.pack(tcx, b, 0, 0, 0).is_some() {
                    self.pending.push(Pending {
                        offset,
                        locations,
                        category,
                        reference: None,
                        job: [left as u32, right as u32, code(v), self.outputs, limit, 0],
                    });
                    self.outputs += 2 + 3 * limit;
                    return true;
                }
            }
            t.words.truncate(left);
            t.regions = regions;
        }
        self.host += 1;
        false
    }
}

impl<'a, 'tcx> TypeChecker<'a, 'tcx> {
    pub(super) fn defer(
        &mut self,
        a: Ty<'tcx>,
        v: ty::Variance,
        b: Ty<'tcx>,
        locations: Locations,
        category: ConstraintCategory<'tcx>,
    ) -> bool {
        let tcx = self.infcx.tcx;
        let Some(batch) = self.batch.as_mut() else {
            return false;
        };
        let index = self.constraints.outlives_constraints.outlives().len();
        if !batch.queue(tcx, a, b, v, index, locations, category) {
            return false;
        }
        if batch.mode == 3 {
            let original = mem::take(&mut self.constraints.outlives_constraints);
            let tick = std::time::Instant::now();
            self.cpu_relation(a, v, b, locations, category)
                .expect("reference relation");
            REFERENCE_NS.fetch_add(tick.elapsed().as_nanos() as u64, Relaxed);
            let expected = mem::replace(&mut self.constraints.outlives_constraints, original);
            self.batch
                .as_mut()
                .unwrap()
                .pending
                .last_mut()
                .unwrap()
                .reference = Some(expected);
        }
        true
    }

    pub(super) fn materialize(&mut self) {
        let Some(batch) = self.batch.take() else {
            return;
        };
        CALLS.fetch_add(batch.calls, Relaxed);
        HOST.fetch_add(batch.host, Relaxed);
        let count = batch.pending.len();
        if count == 0 {
            return;
        }
        let base = 3 + 6 * count;
        let inputs = base + batch.trees.words.len();
        let size = inputs + batch.outputs as usize;
        assert!(size <= 32 * 1024 * 1024);
        let mut data = Vec::with_capacity(size);
        data.extend([inputs as u32, batch.outputs, count as u32]);
        for item in &batch.pending {
            let mut job = item.job;
            job[0] += base as u32;
            job[1] += base as u32;
            data.extend(job);
        }
        data.extend_from_slice(&batch.trees.words);
        data.resize(size, u32::MAX);
        unsafe { live_submit(data.as_mut_ptr()) }
        GROUPS.fetch_add(count.div_ceil(128).min(8) as u64, Relaxed);
        BATCHES.fetch_add(1, Relaxed);
        let constraints = &mut self.constraints.outlives_constraints;
        let original = mem::take(constraints);
        let mut old = original.outlives().iter().copied();
        let mut cursor = 0;
        let mut distinct = 0;
        let mut edges = 0;
        for item in batch.pending {
            // Interleave with synchronous obligations in original query order.
            assert!(item.offset >= cursor);
            while cursor < item.offset {
                constraints.push(old.next().unwrap());
                cursor += 1;
            }
            let start = constraints.outlives().len();
            let result = &data[inputs + item.job[3] as usize..];
            assert!(
                result[0] <= item.job[4] && result[1] <= 1,
                "device MIR mismatch at {:?}",
                item.locations
            );
            distinct += result[1] as u64;
            edges += result[0] as u64;
            for e in result[2..2 + 3 * result[0] as usize].chunks_exact(3) {
                assert_ne!(e[0], e[1]);
                constraints.push(OutlivesConstraint {
                    sup: ty::RegionVid::from_usize(e[0] as usize),
                    sub: ty::RegionVid::from_usize(e[1] as usize),
                    locations: item.locations,
                    span: item.locations.span(self.body),
                    category: item.category,
                    from_closure: false,
                    variance_info: if e[2] == 0 {
                        Info::None
                    } else {
                        batch.trees.info[e[2] as usize - 1]
                    },
                });
            }
            if batch.mode == 3 {
                let expected = item.reference.unwrap();
                assert!(
                    expected
                        .outlives()
                        .iter()
                        .eq(constraints.outlives().iter().skip(start)),
                    "bad constraints at {:?}, expected {:?}, got {:?}",
                    item.locations,
                    expected,
                    constraints
                        .outlives()
                        .iter()
                        .skip(start)
                        .collect::<Vec<_>>()
                );
                AUDITED.fetch_add(1, Relaxed);
            }
        }
        for edge in old {
            constraints.push(edge)
        }
        DEVICE.fetch_add(count as u64, Relaxed);
        DISTINCT.fetch_add(distinct, Relaxed);
        EDGES.fetch_add(edges, Relaxed);
    }
}
