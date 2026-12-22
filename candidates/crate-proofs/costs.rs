// Audit only. Use identical clock boundaries for admitted and retained
// prove_clause operations. Classify before starting the timer.
use std::sync::atomic::AtomicU64;
const N: usize = 9;
static CALLS: [AtomicU64; N] = [const { AtomicU64::new(0) }; N];
static NS: [AtomicU64; N] = [const { AtomicU64::new(0) }; N];

pub(crate) fn class(p: ty::Predicate<'_>, device: bool) -> usize {
    assert_eq!(MODE.load(Relaxed), 3);
    match p.kind().skip_binder() {
        ty::PredicateKind::Clause(ty::ClauseKind::WellFormed(term)) => {
            if device {
                0
            } else if p.has_aliases() {
                2
            } else if term
                .as_type()
                .is_some_and(|t| matches!(t.kind(), ty::Ref(..)))
            {
                3
            } else {
                4
            }
        }
        ty::PredicateKind::Clause(ty::ClauseKind::Trait(_)) => {
            if device {
                1
            } else if p.has_aliases() {
                5
            } else {
                6
            }
        }
        ty::PredicateKind::Clause(ty::ClauseKind::Projection(_)) => 7,
        _ => 8,
    }
}
pub(crate) fn charge(id: usize, ns: u64) {
    CALLS[id].fetch_add(1, Relaxed);
    NS[id].fetch_add(ns, Relaxed);
}
pub(crate) fn write_costs() {
    let pid = std::process::id();
    let ns = NS.each_ref().map(|n| n.load(Relaxed));
    let calls = CALLS.each_ref().map(|n| n.load(Relaxed));
    let out = std::path::PathBuf::from(std::env::var_os("LIVE_STATS").unwrap())
        .join(format!("{pid}.costs.json"));
    std::fs::write(out, format!("[{pid},{calls:?},{ns:?}]\n")).unwrap();
}
