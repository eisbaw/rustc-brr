// rustc's structural WF visitor visits a reference before its referent.
// Reproduce its canonical response's first-occurrence order. Type-outlives
// facts are registered with rustc immediately, never asserted to hold by CUDA.
use rustc_infer::traits::ObligationCause;
use rustc_span::Span;
use smallvec::SmallVec;
static EFFECTS: [AtomicU64; 3] = [const { AtomicU64::new(0) }; 3];

struct Effects<'tcx> {
    outlives: SmallVec<[(Ty<'tcx>, ty::Region<'tcx>); 4]>,
    before: Option<(usize, usize, usize)>,
}
fn sizes(infcx: &InferCtxt<'_>) -> (usize, usize, usize) {
    let n = infcx.inner.borrow().type_outlives_constraints().len();
    infcx.with_region_constraints(|d| (n, d.constraints.len(), d.verifys.len()))
}
impl<'tcx> Effects<'tcx> {
    fn collect(infcx: &InferCtxt<'tcx>, p: ty::Predicate<'tcx>, audit: bool) -> Self {
        assert!(!infcx.tcx.assumptions_on_binders_any());
        let ty::PredicateKind::Clause(ty::ClauseKind::WellFormed(term)) =
            p.kind().no_bound_vars().unwrap()
        else {
            unreachable!()
        };
        let ty = term.as_type().unwrap();
        let mut outlives = SmallVec::new();
        if !ty.is_global() {
            for arg in ty.walk() {
                if let ty::GenericArgKind::Type(t) = arg.kind()
                    && let ty::Ref(r, sup, _) = t.kind()
                    && !sup.is_global()
                    && !outlives.contains(&(sup, r))
                {
                    outlives.push((sup, r));
                }
            }
        }
        if !outlives.is_empty() {
            EFFECTS[0].fetch_add(1, Relaxed);
            EFFECTS[1].fetch_add(outlives.len() as u64, Relaxed);
        }
        Self {
            outlives,
            before: audit.then(|| sizes(infcx)),
        }
    }
    fn apply(self, infcx: &InferCtxt<'tcx>, span: Span) {
        for (sup, r) in self.outlives {
            infcx.register_type_outlives_constraint(
                sup,
                r,
                &ObligationCause::dummy_with_span(span),
            );
        }
    }
    fn compare(self, infcx: &InferCtxt<'tcx>) {
        let (before, c, v) = self.before.unwrap();
        let expected = (before + self.outlives.len(), c, v);
        assert_eq!(
            sizes(infcx),
            expected,
            "unexpected lifetime effects {:?}",
            self.outlives
        );
        let inner = infcx.inner.borrow();
        for (i, &(t, r)) in self.outlives.iter().enumerate() {
            let fact = &inner.type_outlives_constraints()[before + i];
            assert_eq!((fact.sup_type, fact.sub_region), (t, r));
        }
        EFFECTS[2].fetch_add(self.outlives.len() as u64, Relaxed);
    }
}
fn write_effects() {
    let path = std::path::PathBuf::from(std::env::var_os("LIVE_STATS").unwrap())
        .join(format!("{}.effects", std::process::id()));
    let values = EFFECTS.each_ref().map(|n| n.load(Relaxed));
    std::fs::write(path, format!("{values:?}")).unwrap();
}
