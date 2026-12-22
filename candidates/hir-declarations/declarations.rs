// Selection::enter consumes the phase marker once. Nested speculative
// solver calls are therefore never item or body proof producers.
static DECLARATIONS: [AtomicU64; 9] = [const { AtomicU64::new(0) }; 9];

fn no_declaration_effects(p: ty::Predicate<'_>) -> bool {
    let Some(ty::PredicateKind::Clause(ty::ClauseKind::WellFormed(term))) =
        p.kind().no_bound_vars()
    else {
        return false;
    };
    let Some(t) = term.as_type() else {
        return false;
    };
    t.is_global() || !t.walk().any(|a| {
        matches!(a.kind(),ty::GenericArgKind::Type(u) if matches!(u.kind(),ty::Ref(_,inner,_) if !inner.is_global()))
    })
}

fn write_declarations() {
    let path = std::path::PathBuf::from(std::env::var_os("LIVE_STATS").unwrap())
        .join(format!("{}.declarations", std::process::id()));
    let values = DECLARATIONS.each_ref().map(|n| n.load(Relaxed));
    std::fs::write(path, format!("{values:?}")).unwrap();
}
