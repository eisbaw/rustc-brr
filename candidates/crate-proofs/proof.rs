// Only independent positive proofs that cannot change inference or region
// constraints may cross the end of a body. The GPU verdict gates codegen.
use rustc_attr_ir::lang_items::LangItem;
use rustc_middle::ty::CallerBoundsIterator;
use rustc_middle::ty::{self, Ty, TyCtxt, TypeVisitableExt};
use std::sync::Mutex;
use std::sync::atomic::{AtomicU32, Ordering::Relaxed};

unsafe extern "C" {
    #[cfg(not(live_selection))]
    fn live_start();
    #[cfg(live_selection)]
    fn host_prove(data: *mut u32);
    #[cfg(not(live_selection))]
    fn live_stop() -> u64;
    fn live_submit(data: *mut u32);
}

const WF: u32 = 1;
const SIZED: u32 = 2;
const META: u32 = 4;
static MODE: AtomicU32 = AtomicU32::new(0);
static CRATE: Mutex<Option<Batch>> = Mutex::new(None);

fn marker(tcx: TyCtxt<'_>, clause: ty::TraitClause<'_>) -> Option<u32> {
    if clause.polarity != ty::ClausePolarity::Positive {
        return None;
    }
    match tcx.as_lang_item(clause.def_id()) {
        Some(LangItem::Sized) => Some(SIZED),
        Some(LangItem::MetaSized) => Some(META),
        _ => None,
    }
}

#[derive(Default)]
pub(crate) struct Batch {
    words: Vec<u32>,
    jobs: Vec<[u32; 5]>,
    bounds: Option<u32>,
    worker: bool,
    sealed: bool,
    // Clauses, admitted, WF, composite WF, generic size, checked, audit ns,
    // submissions, blocks, contributing bodies, negative controls, wait ns.
    counts: [u64; 12],
}

impl Batch {
    pub(crate) fn new() -> Self {
        Self {
            worker: MODE.load(Relaxed) != 1 || cfg!(live_selection),
            ..Default::default()
        }
    }

    fn environment<'tcx>(&mut self, tcx: TyCtxt<'tcx>, env: ty::ParamEnv<'tcx>) -> u32 {
        if let Some(end) = self.bounds {
            return end;
        }
        for c in env.caller_bounds().all_clauses(tcx).iter() {
            if let Some(ty::ClauseKind::Trait(tr)) = c.no_bound_vars()
                && let Some(v) = marker(tcx, tr)
                && let ty::Param(param) = tr.self_ty().kind()
            {
                assert!(param.index < 1 << 24);
                self.words
                    .push((param.index << 8) | if v == SIZED { SIZED | META } else { META });
            }
        }
        let end = self.words.len() as u32;
        self.bounds = Some(end);
        end
    }

    // Encode shape and declaration requirements, never a proof result.
    // A reference with a nonglobal referent may imply T:'a. A projection
    // may require normalization. Both have to be resolved synchronously.
    fn tree<'tcx>(
        &mut self,
        tcx: TyCtxt<'tcx>,
        t: Ty<'tcx>,
        space: usize,
        depth: usize,
    ) -> Option<()> {
        if space == 0 || depth > 32 {
            return None;
        }
        let op = match t.kind() {
            ty::Bool | ty::Uint(_) | ty::Int(_) | ty::Float(_) | ty::Char | ty::Never => 1,
            ty::Str => 2,
            ty::Param(p) if p.index < 1 << 24 => 3 | (p.index << 8),
            ty::Ref(_, u, _) if u.is_global() => {
                self.tree(tcx, u, space, depth + 1)?;
                4
            }
            ty::RawPtr(u, _) => {
                self.tree(tcx, u, space, depth + 1)?;
                4
            }
            ty::Slice(u) => {
                self.tree(tcx, u, space, depth + 1)?;
                5
            }
            ty::Tuple(args) if args.len() <= space => {
                for (i, u) in args.iter().enumerate() {
                    self.tree(tcx, u, space - i, depth + 1)?;
                    if i + 1 < args.len() {
                        self.words.push(6)
                    }
                }
                8 | ((args.len() as u32) << 8)
            }
            ty::Adt(def, args) if args.len() <= space => {
                if def
                    .sizedness_constraint(tcx, ty::SizedTraitKind::Sized)
                    .is_some()
                {
                    return None;
                }
                let clauses = tcx.clauses_of(def.did());
                if clauses.parent.is_some() {
                    return None;
                }
                let mut requirements = [WF; 32];
                for (c, _) in clauses.instantiate_own_identity() {
                    let ty::ClauseKind::Trait(tr) = c.skip_norm_wip().kind().no_bound_vars()?
                    else {
                        return None;
                    };
                    let ty::Param(param) = tr.self_ty().kind() else {
                        return None;
                    };
                    *requirements.get_mut(param.index as usize)? |= marker(tcx, tr)?;
                }
                for (i, arg) in args.iter().enumerate() {
                    // Lifetimes alone have no structural type requirements. Reject
                    // declarations with outlives clauses in the loop above.
                    if cfg!(live_selection)
                        && matches!(arg.kind(), ty::GenericArgKind::Lifetime(_))
                        && requirements[i] == WF
                    {
                        self.words.push(1);
                        continue;
                    }
                    let ty::GenericArgKind::Type(u) = arg.kind() else {
                        return None;
                    };
                    self.tree(tcx, u, space - i, depth + 1)?;
                    self.words.push(7 | (requirements[i] << 8));
                }
                9 | ((args.len() as u32) << 8)
            }
            _ => return None,
        };
        self.words.push(op);
        Some(())
    }

    pub(crate) fn admit<'tcx>(
        &mut self,
        tcx: TyCtxt<'tcx>,
        env: ty::ParamEnv<'tcx>,
        p: ty::Predicate<'tcx>,
    ) -> bool {
        self.counts[0] += 1;
        if !self.worker {
            return false;
        }
        let (goal, t) = match p.kind().no_bound_vars() {
            Some(ty::PredicateKind::Clause(ty::ClauseKind::WellFormed(term))) => {
                let Some(t) = term.as_type() else {
                    return false;
                };
                (WF, t)
            }
            Some(ty::PredicateKind::Clause(ty::ClauseKind::Trait(tr))) => {
                let Some(goal) = marker(tcx, tr) else {
                    return false;
                };
                (goal, tr.self_ty())
            }
            _ => return false,
        };
        let end = self.environment(tcx, env);
        let start = self.words.len();
        if self.tree(tcx, t, 32, 0).is_none() {
            self.words.truncate(start);
            return false;
        }
        self.counts[1] += 1;
        if goal == WF {
            self.counts[2] += 1;
            if self.words.len() > start + 1 {
                self.counts[3] += 1
            }
        } else if matches!(t.kind(), ty::Param(_)) {
            self.counts[4] += 1;
        }
        self.jobs
            .push([start as u32, self.words.len() as u32, 0, end, goal]);
        true
    }
    pub(crate) fn audit(&self) -> bool {
        MODE.load(Relaxed) == 3
    }
    pub(crate) fn checked(&mut self, ns: u64) {
        self.counts[5] += 1;
        self.counts[6] += ns;
    }
    pub(crate) fn enqueue(mut self) {
        let mut batch = CRATE.lock().unwrap();
        let all = batch.as_mut().unwrap();
        assert!(!all.sealed, "MIR visitor ran after proof barrier");
        if !self.jobs.is_empty() {
            self.counts[9] = 1;
            let base = u32::try_from(all.words.len()).unwrap();
            for mut j in self.jobs {
                for v in &mut j[..4] {
                    *v = v.checked_add(base).unwrap()
                }
                all.jobs.push(j);
            }
            all.words.extend(self.words);
        }
        for (sum, v) in all.counts.iter_mut().zip(self.counts) {
            *sum += v
        }
    }
}

pub(crate) fn begin(mode: &str) {
    let m = match mode {
        "cpu" => 1,
        #[cfg(live_selection)]
        "hir" => 2,
        "gpu" => 2,
        "audit" => 3,
        _ => panic!(),
    };
    assert_eq!(MODE.swap(m, Relaxed), 0);
    *CRATE.lock().unwrap() = Some(Batch::new());
    #[cfg(not(live_selection))]
    if m != 1 {
        unsafe { live_start() }
    }
}

pub fn prove_crate(failed: bool) {
    let mut batch = CRATE.lock().unwrap();
    let b = batch.as_mut().unwrap();
    if b.sealed {
        assert!(failed);
        return;
    }
    b.sealed = true;
    if b.jobs.is_empty() {
        return;
    }
    let real = b.jobs.len();
    // str: Sized, a missing caller bound, and an invalid tuple prefix.
    for (tree, goal) in [
        (&[2][..], SIZED),
        (&[3][..], SIZED),
        (&[2, 6, 1, 8 | (2 << 8)][..], WF),
    ] {
        let start = b.words.len() as u32;
        b.words.extend_from_slice(tree);
        b.jobs.push([start, b.words.len() as u32, 0, 0, goal]);
    }
    let count = b.jobs.len();
    let base = 3 + 5 * count;
    let inputs = base + b.words.len();
    assert!(inputs + count <= 32 * 1024 * 1024);
    let mut data = Vec::with_capacity(inputs + count);
    data.extend([inputs as u32, count as u32, count as u32]);
    for job in &mut b.jobs {
        for v in &mut job[..4] {
            *v += base as u32
        }
        data.extend_from_slice(job);
    }
    data.extend_from_slice(&b.words);
    data.resize(inputs + count, u32::MAX);
    let tick = std::time::Instant::now();
    let host = cfg!(live_selection) && MODE.load(Relaxed) == 1;
    if host {
        #[cfg(live_selection)]
        unsafe {
            host_prove(data.as_mut_ptr())
        }
    } else {
        unsafe { live_submit(data.as_mut_ptr()) }
    }
    b.counts[11] = tick.elapsed().as_nanos() as u64;
    for (i, &v) in data[inputs..].iter().enumerate() {
        let j = b.jobs[i];
        assert_eq!(
            v,
            (i < real) as u32,
            "failed proof {i} goal {} bounds {:?} type {:?}",
            j[4],
            &data[j[2] as usize..j[3] as usize],
            &data[j[0] as usize..j[1] as usize]
        );
    }
    b.counts[7] = 1;
    if !host {
        b.counts[8] = count.div_ceil(128).min(8) as u64;
    }
    b.counts[10] = (count - real) as u64;
}
pub(crate) fn metrics() -> [u64; 12] {
    let batch = CRATE.lock().unwrap();
    let b = batch.as_ref().unwrap();
    assert!(b.jobs.is_empty() || b.sealed && b.counts[7] == 1);
    assert_eq!(b.counts[5], if b.audit() { b.counts[1] } else { 0 });
    b.counts
}
#[cfg(not(live_selection))]
pub(crate) fn finish() {
    let c = metrics();
    let m = MODE.swap(0, Relaxed);
    assert_eq!(c[8], if m == 1 { 0 } else { unsafe { live_stop() } });
}
