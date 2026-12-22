// Appended inside the pinned trait selection provider. IDs are local to
// this rustc process. A job never indexes another ParamEnv's facts.
static RULES: [AtomicU64; 13] = [const { AtomicU64::new(0) }; 13];
const BOUND: u32 = 8;

fn owner_key(args: ty::GenericArgs<'_>) -> Option<[u32; 2]> {
    let ty::Param(p) = args.type_at(0).kind() else {
        return None;
    };
    let region = match args.len() {
        1 => 0,
        2 => {
            let ty::GenericArgKind::Lifetime(r) = args[1].kind() else {
                return None;
            };
            match r.kind() {
                ty::ReEarlyParam(e) => e.index.checked_add(2)?,
                ty::ReStatic => 1,
                _ => return None,
            }
        }
        _ => return None,
    };
    Some([p.index, region])
}

struct Rules<'tcx> {
    env: Option<ty::ParamEnv<'tcx>>,
    batch: Batch,
    // Rule kinds, lifetime jobs, declaration jobs, audit checks, ns by
    // kind, declaration ns, candidate jobs and caller facts transmitted,
    // proofs with no direct fact (audit only).
    stats: [u64; 13],
}
impl<'tcx> Rules<'tcx> {
    fn new() -> Self {
        Self {
            env: None,
            batch: Batch::new(),
            stats: [0; 13],
        }
    }

    fn environment(&mut self, tcx: TyCtxt<'tcx>, env: ty::ParamEnv<'tcx>) -> Option<u32> {
        if let Some(old) = self.env {
            return (old == env).then_some(self.batch.bounds.unwrap());
        }
        self.env = Some(env);
        for c in env.caller_bounds().all_clauses(tcx).iter() {
            if let Some(ty::ClauseKind::Trait(tr)) = c.no_bound_vars()
                && tr.polarity == ty::ClausePolarity::Positive
                && let Some([p, r]) = owner_key(tr.trait_ref.args)
            {
                let id = tr.def_id();
                self.batch
                    .words
                    .extend([p, r, id.krate.as_u32(), id.index.as_u32()]);
            }
        }
        let end = u32::try_from(self.batch.words.len()).unwrap();
        self.batch.bounds = Some(end);
        Some(end)
    }

    fn admit(
        &mut self,
        tcx: TyCtxt<'tcx>,
        env: ty::ParamEnv<'tcx>,
        predicate: ty::Predicate<'tcx>,
        declaration: bool,
    ) -> Option<usize> {
        if predicate.has_non_region_infer()
            || predicate.has_escaping_bound_vars()
            || predicate.has_placeholders()
            || predicate.has_opaque_types()
        {
            return None;
        }
        let (t, requested) = match predicate.kind().no_bound_vars()? {
            ty::PredicateKind::Clause(ty::ClauseKind::WellFormed(term)) => (term.as_type()?, None),
            ty::PredicateKind::Clause(ty::ClauseKind::Trait(tr))
                if tr.polarity == ty::ClausePolarity::Positive
                    && !tcx.trait_is_auto(tr.def_id())
                    && !tcx.is_trait_alias(tr.def_id()) =>
            {
                (tr.self_ty(), Some(tr))
            }
            _ => return None,
        };
        let (kind, owner, args, projection) = match t.kind() {
            ty::Param(_) => {
                let tr = requested?;
                if marker(tcx, tr).is_some() {
                    return None;
                }
                (1, tr.def_id(), tr.trait_ref.args, None)
            }
            ty::Alias(
                _,
                ty::AliasTy {
                    kind: ty::Projection { def_id },
                    args,
                    ..
                },
            ) => {
                let owner = tcx.parent(def_id);
                if tcx.generics_of(owner).count() != args.len()
                    || tcx
                        .clauses_of(def_id)
                        .instantiate_own_identity()
                        .next()
                        .is_some()
                    || requested.is_some_and(|tr| tr.trait_ref.args.len() != 1)
                    || env.caller_bounds().all_clauses(tcx).iter().any(|c| {
                        matches!(c.skip_binder(),
                        ty::ClauseKind::Projection(eq) if eq.def_id()==def_id)
                    })
                {
                    return None;
                }
                (
                    if requested.is_some() { 3 } else { 2 },
                    owner,
                    args,
                    Some(def_id),
                )
            }
            _ => return None,
        };
        let [param, life] = owner_key(args)?;
        let end = self.environment(tcx, env)?;
        self.stats[10] += 1;
        let krate = owner.krate.as_u32();
        let index = owner.index.as_u32();
        let start = self.batch.words.len();
        self.batch.words.extend([kind, param, life, krate, index]);
        // Filter by trait family only. The device matches the actual
        // receiver and lifetime, including all premises of a blanket impl.
        let facts = self.batch.words[..end as usize].chunks_exact(4);
        let family = |k, i| facts.clone().any(|f| f[2] == k && f[3] == i);
        let mut possible = family(krate, index);
        if kind == 1 && life == 0 {
            let mut alternatives = Vec::new();
            'alternative: for &id in tcx.trait_impls_of(owner).blanket_impls() {
                if tcx.impl_polarity(id) != ty::ImplPolarity::Positive
                    || tcx.generics_of(id).count() != 1
                    || !matches!(tcx.impl_trait_ref(id).skip_binder().self_ty().kind(),ty::Param(p) if p.index==0)
                {
                    continue;
                }
                let mut premises = Vec::new();
                for (c, _) in tcx.clauses_of(id).instantiate_own_identity() {
                    let Some(tr) = c
                        .skip_norm_wip()
                        .as_trait_clause()
                        .and_then(|b| b.no_bound_vars())
                    else {
                        continue 'alternative;
                    };
                    let dep = tr.def_id();
                    if tr.polarity != ty::ClausePolarity::Positive
                        || owner_key(tr.trait_ref.args) != Some([0, 0])
                        || !family(dep.krate.as_u32(), dep.index.as_u32())
                    {
                        continue 'alternative;
                    }
                    premises.extend([dep.krate.as_u32(), dep.index.as_u32()]);
                }
                if !premises.is_empty() {
                    possible = true;
                    alternatives.push((premises.len() / 2) as u32);
                    alternatives.extend(premises);
                }
            }
            self.batch.words.extend(alternatives);
        }
        if !possible {
            self.batch.words.truncate(start);
            return None;
        }
        if let (Some(tr), Some(def_id)) = (requested, projection) {
            let id = tr.def_id();
            self.batch
                .words
                .extend([id.krate.as_u32(), id.index.as_u32()]);
            // Caller bounds establish the owner. The associated item's
            // declared predicates supply facts about its result.
            for c in tcx
                .item_bounds(def_id)
                .instantiate_identity()
                .skip_norm_wip()
            {
                if let Some(bound) = c.as_trait_clause().and_then(|b| b.no_bound_vars())
                    && bound.polarity == ty::ClausePolarity::Positive
                    && bound.trait_ref.args.len() == 1
                    && let ty::Alias(
                        _,
                        ty::AliasTy {
                            kind: ty::Projection { def_id: did },
                            args: declared_args,
                            ..
                        },
                    ) = bound.self_ty().kind()
                    && did == def_id
                    && declared_args == ty::GenericArgs::identity_for_item(tcx, def_id)
                {
                    let id = bound.def_id();
                    self.batch
                        .words
                        .extend([id.krate.as_u32(), id.index.as_u32()]);
                }
            }
            // No applicable declaration means normalization or impl search.
            if !self.batch.words[start + 7..]
                .chunks_exact(2)
                .any(|f| f[0] == id.krate.as_u32() && f[1] == id.index.as_u32())
            {
                self.batch.words.truncate(start);
                return None;
            }
        }
        let stop = self.batch.words.len();
        self.batch
            .jobs
            .push([start as u32, stop as u32, 0, end, BOUND]);
        let k = kind as usize - 1;
        self.stats[k] += 1;
        self.stats[3] += u64::from(life != 0);
        self.stats[4] += u64::from(declaration);
        self.batch.counts[0] += 1;
        self.batch.counts[1] += 1;
        Some(k)
    }

    fn checked(&mut self, k: usize, ns: u64, decl: bool) {
        let j = self.batch.jobs.last().unwrap();
        let q = &self.batch.words[j[0] as usize..j[1] as usize];
        if k == 0
            && !self.batch.words[..j[3] as usize]
                .chunks_exact(4)
                .any(|f| f == &q[1..5])
        {
            self.stats[12] += 1;
        }
        self.stats[5] += 1;
        self.stats[6 + k] += ns;
        self.stats[9] += ns * u64::from(decl);
        self.batch.checked(ns);
    }
    fn enqueue(mut self) {
        if !self.batch.jobs.is_empty() {
            self.stats[11] = u64::from(self.batch.bounds.unwrap() / 4);
            self.batch.enqueue();
        }
        for (total, n) in RULES.iter().zip(self.stats) {
            total.fetch_add(n, Relaxed);
        }
    }
}
fn write_rules() {
    let path = std::path::PathBuf::from(std::env::var_os("LIVE_STATS").unwrap())
        .join(format!("{}.rules", std::process::id()));
    let values = RULES.each_ref().map(|n| n.load(Relaxed));
    std::fs::write(path, format!("{values:?}")).unwrap();
}
