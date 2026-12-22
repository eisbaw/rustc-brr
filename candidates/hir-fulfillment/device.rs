// Appended to the shared proof encoder inside rustc_trait_selection. Only
// intercept the top-level engine of select_obligations_where_possible.
// Speculative probes must be able to fail without failing the whole crate.
use crate::solve::Certainty;
use rustc_infer::infer::InferCtxt;
use rustc_infer::traits::PredicateObligation;
use rustc_next_trait_solver::solve::{GoalEvaluation, HasChanged};
use std::cell::Cell;
use std::sync::atomic::AtomicU64;
use std::time::Instant;

thread_local! { static ARMED: Cell<bool> = const { Cell::new(false) }; }
pub fn select<T>(f: impl FnOnce() -> T) -> T {
    struct Restore(bool);
    impl Drop for Restore {
        fn drop(&mut self) {
            ARMED.set(self.0);
        }
    }
    let _reset = Restore(ARMED.replace(true));
    f()
}
pub fn start(mode: &str) {
    begin(mode);
}

static TIMES: [AtomicU64; 6] = [const { AtomicU64::new(0) }; 6];
pub(crate) struct Selection<'tcx> {
    batch: Batch,
    env: Option<ty::ParamEnv<'tcx>>,
    // Evaluated, WF, displaced with inference at entry, all ns, WF ns, submitted tree and bound words.
    stats: [u64; 6],
}
impl<'tcx> Selection<'tcx> {
    pub(crate) fn enter(infcx: &InferCtxt<'tcx>) -> Option<Self> {
        if !ARMED.take()
            || !infcx.in_hir_typeck
            || infcx.considering_regions
            || infcx.num_open_snapshots() != 0
            || infcx.obligation_inspector.get().is_some()
            || infcx.tcx.disable_trait_solver_fast_paths()
        {
            return None;
        }
        Some(Self {
            batch: Batch::new(),
            env: None,
            stats: [0; 6],
        })
    }
    #[inline]
    pub(crate) fn evaluate<E>(
        &mut self,
        infcx: &InferCtxt<'tcx>,
        o: &PredicateObligation<'tcx>,
        fast_retry: impl FnOnce() -> bool,
        original: impl FnOnce() -> Result<GoalEvaluation<TyCtxt<'tcx>>, E>,
    ) -> Result<GoalEvaluation<TyCtxt<'tcx>>, E> {
        self.stats[0] += 1;
        let wf = matches!(
            o.predicate.kind().skip_binder(),
            ty::PredicateKind::Clause(ty::ClauseKind::WellFormed(_))
        );
        let mut pending = None;
        if wf {
            self.stats[1] += 1;
            // evaluate_goal_raw resolves regions and the environment too.
            // A stalled goal taking a fast retry instead retains the input.
            let goal = infcx.deeply_resolve_via_unification_table(o.as_goal());
            let resolved = goal.predicate;
            if !resolved.has_non_region_infer()
                && !resolved.has_aliases()
                && !resolved.has_escaping_bound_vars()
                && !resolved.has_placeholders()
                && self.env.is_none_or(|e| e == goal.param_env)
                && !fast_retry()
            {
                // All jobs in this batch share exactly one parameter environment.
                self.env = Some(goal.param_env);
                if self.batch.admit(infcx.tcx, goal.param_env, resolved) {
                    self.stats[2] += o.predicate.has_non_region_infer() as u64;
                    if !self.batch.audit() {
                        // No dependent goal consumes the verdict. The batch is
                        // mandatory before codegen. Let rustc retain the normal
                        // region-dependent goal bookkeeping below this call.
                        return Ok(GoalEvaluation {
                            goal,
                            certainty: Certainty::Yes,
                            has_changed: HasChanged::No,
                            stalled_on: None,
                        });
                    }
                    pending = Some(goal);
                }
            }
        }
        if !self.batch.audit() {
            return original();
        }
        let tick = Instant::now();
        let result = original();
        let ns = tick.elapsed().as_nanos() as u64;
        self.stats[3] += ns;
        if wf {
            self.stats[4] += ns;
        }
        if let Some(p) = pending {
            let Ok(r) = &result else {
                panic!("rejected {p:?}")
            };
            assert!(
                matches!(r.certainty, Certainty::Yes)
                    && r.has_changed == HasChanged::No
                    && r.stalled_on.is_none(),
                "unexpected effects {p:?}"
            );
            assert_eq!(r.goal.predicate, p.predicate);
            assert_eq!(r.goal.param_env, p.param_env);
            self.batch.checked(ns);
        }
        result
    }
    pub(crate) fn enqueue(mut self) {
        if self.stats[0] == 0 {
            return;
        }
        // Batch::enqueue only copies a nonempty payload. Failed encodings
        // can leave an unused caller environment in its scratch space.
        if !self.batch.jobs.is_empty() {
            self.stats[5] = self.batch.words.len() as u64;
        }
        for (total, n) in TIMES.iter().zip(self.stats) {
            total.fetch_add(n, Relaxed);
        }
        self.batch.enqueue();
    }
}

pub fn finish() -> u64 {
    let counts = metrics();
    let stats = TIMES.each_ref().map(|n| n.load(Relaxed));
    let path = std::path::PathBuf::from(std::env::var_os("LIVE_STATS").unwrap())
        .join(format!("{}.selection", std::process::id()));
    std::fs::write(path, format!("[{counts:?},{stats:?}]")).unwrap();
    counts[8]
}
