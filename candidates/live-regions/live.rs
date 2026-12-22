// Compiled into the pinned provider. Only the audit mode runs both solvers.
use std::sync::atomic::{AtomicU64, AtomicUsize, Ordering::Relaxed};
use std::time::Instant;

unsafe extern "C" {
    fn live_start();
    fn live_stop() -> u64;
    fn live_submit(data: *mut u32);
}

static COMPACT: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);
static MODE: AtomicUsize = AtomicUsize::new(0);
static SOLVES: AtomicU64 = AtomicU64::new(0);
static CPU: AtomicU64 = AtomicU64::new(0);
static GPU: AtomicU64 = AtomicU64::new(0);
static VERIFIED: AtomicU64 = AtomicU64::new(0);
static REGIONS: AtomicU64 = AtomicU64::new(0);
static GROUPS: AtomicU64 = AtomicU64::new(0);
static TOTAL_NS: AtomicU64 = AtomicU64::new(0);
static WAIT_NS: AtomicU64 = AtomicU64::new(0);
static LARGEST: AtomicU64 = AtomicU64::new(0);
static ACTIVE: AtomicU64 = AtomicU64::new(0);
static PEAK: AtomicU64 = AtomicU64::new(0);

pub fn begin(mode: &str) {
    COMPACT.store(mode.ends_with("-scc"), Relaxed);
    let code = match mode {
        "cpu" => 1,
        "gpu" | "gpu-scc" => 2,
        "audit" | "audit-scc" => 3,
        _ => panic!("invalid solver"),
    };
    assert_eq!(MODE.swap(code, Relaxed), 0);
    if code != 1 {
        unsafe { live_start() };
    }
}

pub fn finish() {
    let mode = MODE.swap(0, Relaxed);
    let groups = if mode == 1 { 0 } else { unsafe { live_stop() } };
    assert_eq!(groups, GROUPS.load(Relaxed));
    let n = SOLVES.load(Relaxed);
    assert_eq!(CPU.load(Relaxed), if mode == 2 { 0 } else { n });
    assert_eq!(GPU.load(Relaxed), if mode == 1 { 0 } else { n });
    assert_eq!(VERIFIED.load(Relaxed), if mode == 3 { n } else { 0 });
}

pub fn snapshot() -> [u64; 10] {
    [
        SOLVES.load(Relaxed),
        CPU.load(Relaxed),
        GPU.load(Relaxed),
        VERIFIED.load(Relaxed),
        REGIONS.load(Relaxed),
        GROUPS.load(Relaxed),
        TOTAL_NS.load(Relaxed),
        WAIT_NS.load(Relaxed),
        PEAK.load(Relaxed),
        LARGEST.load(Relaxed),
    ]
}

thread_local! {
    static DATA:std::cell::RefCell<Vec<u32>>=const{std::cell::RefCell::new(Vec::new())};
}

impl<'tcx> RegionInferenceContextInner<'tcx> {
    fn device_values(
        &self,
        placeholder_indices: crate::region_infer::values::PlaceholderIndices<'tcx>,
    ) -> RegionValues<'tcx, ConstraintSccIndex> {
        let free = self.universal_region_relations.universal_regions.len();
        assert_eq!(
            self.universal_region_relations
                .universal_regions
                .fr_static
                .index(),
            0
        );
        let map = self.liveness_constraints.location_map().clone();
        let points = free + placeholder_indices.len();
        let size = points + map.num_points();
        let n = self.definitions.len();
        assert!(
            (1..=65536).contains(&n) && (1..=n).contains(&free) && size < 65536,
            "region dimensions {n} {free} {size}"
        );
        LARGEST.fetch_max(n as u64, Relaxed);
        let compact = COMPACT.load(Relaxed);
        let n = if compact {
            self.constraint_sccs.num_sccs()
        } else {
            n
        };
        // Zero implicit endpoints switches the GPU to explicit SCC seeds.
        let implicit = if compact { 0 } else { free };
        let stride = size.div_ceil(32);
        DATA.with_borrow_mut(|data| {
            data.clear();
            data.extend([0, 0, n as u32, implicit as u32, size as u32, 0]);
            data.resize(6 + implicit, 0);
            for (r, def) in self.definitions.iter_enumerated() {
                let node = if compact {
                    self.constraint_sccs.scc(r).as_u32()
                } else {
                    r.as_u32()
                };
                match def.origin {
                    NllRegionVariableOrigin::FreeRegion => {
                        assert!(r.index() < free);
                        if compact {
                            let bit = r.as_u32();
                            data.extend([node, bit | (bit << 16)]);
                        }
                    }
                    NllRegionVariableOrigin::Placeholder(ph) => {
                        let bit = (free + placeholder_indices.lookup_index(ph).index()) as u32;
                        data.extend([node, bit | (bit << 16)]);
                    }
                    NllRegionVariableOrigin::Existential { .. } => assert!(r.index() >= free),
                }
                if let Some(set) = self.liveness_constraints.point_liveness(r) {
                    for range in set.iter_intervals() {
                        let lo = (points + range.start.index()) as u32;
                        let hi = (points + range.last.index()) as u32;
                        assert!(lo <= hi && hi < size as u32);
                        data.extend([node, lo | (hi << 16)]);
                    }
                }
            }
            data[5] = ((data.len() - 6 - implicit) / 2) as u32;
            let table = data.len();
            if compact {
                data.resize(table + n + 1, 0);
                for s in self.constraint_sccs.all_sccs() {
                    data.extend(
                        self.constraint_sccs
                            .successors(s)
                            .iter()
                            .map(|t| t.as_u32()),
                    );
                    data[table + s.index() + 1] = (data.len() - table - n - 1) as u32;
                }
            } else {
                // The raw variant uses only original outlives edges.
                let edges = self.constraints.outlives();
                data.resize(table + n + 1 + edges.len(), 0);
                for e in edges.iter() {
                    data[table + e.sup.index()] += 1;
                }
                for i in 1..n {
                    data[table + i] += data[table + i - 1];
                }
                data[table + n] = edges.len() as u32;
                for e in edges.iter() {
                    data[table + e.sup.index()] -= 1;
                    let dst = table + n + 1 + data[table + e.sup.index()] as usize;
                    data[dst] = e.sub.as_u32();
                }
            }
            data[1] = data.len() as u32;
            let matrix = data.len() + implicit;
            data[0] = matrix as u32;
            data.resize(matrix + stride * n, u32::MAX);
            let start = Instant::now();
            let active = ACTIVE.fetch_add(1, Relaxed) + 1;
            PEAK.fetch_max(active, Relaxed);
            // The call holds this vector exclusively until every participating
            // block publishes its completion through a system-scope atomic.
            unsafe { live_submit(data.as_mut_ptr()) };
            ACTIVE.fetch_sub(1, Relaxed);
            WAIT_NS.fetch_add(start.elapsed().as_nanos() as u64, Relaxed);
            GROUPS.fetch_add(stride.min(8) as u64, Relaxed);
            GPU.fetch_add(1, Relaxed);
            let mut values = RegionValues::new(map, free, placeholder_indices);
            if compact {
                for s in self.constraint_sccs.all_sccs() {
                    let idx = matrix + stride * s.index();
                    values.import_row(s, &data[idx..idx + stride], free);
                }
                return values;
            }
            let mut seen = vec![None; self.constraint_sccs.num_sccs()];
            for r in self.definitions.indices() {
                let scc = self.constraint_sccs.scc(r);
                let idx = matrix + stride * r.index();
                let row = &data[idx..idx + stride];
                if let Some(other) = seen[scc.index()] {
                    assert_eq!(row, &data[other..other + stride]);
                } else {
                    seen[scc.index()] = Some(idx);
                    values.import_row(scc, row, free);
                }
            }
            values
        })
    }
}
