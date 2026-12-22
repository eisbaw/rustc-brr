        let trait_goal = matches!(
            o.predicate.kind().skip_binder(),
            ty::PredicateKind::Clause(ty::ClauseKind::Trait(_))
        );
        let mut rule = None;
        if wf || trait_goal {
            self.stats[1] += u64::from(wf);
            let goal = infcx.deeply_resolve_via_unification_table(o.as_goal());
            let resolved = goal.predicate;
            if !resolved.has_non_region_infer()
                && !resolved.has_escaping_bound_vars()
                && !resolved.has_placeholders()
                && !fast_retry()
            {
                let extended = resolved.has_aliases() || (!size_goal && trait_goal);
                let admitted = if extended {
                    rule = self.rules.admit(infcx.tcx, goal.param_env, resolved, self.declaration);
                    rule.is_some()
                } else if self.env.is_none_or(|e| e == goal.param_env)
                    && (!wf || !self.declaration || no_declaration_effects(resolved))
                {
                    self.env = Some(goal.param_env);
                    self.sizes.attempts += u64::from(size_goal);
                    self.batch.admit(infcx.tcx, goal.param_env, resolved)
                } else {
                    false
                };
                if admitted {
                    let facts = if wf && !extended {
                        Effects::collect(infcx, resolved, self.batch.audit())
                    } else {
                        if !extended {
                            self.sizes.record(self.batch.jobs.last().unwrap());
                        }
                        Effects {outlives: SmallVec::new(), before:self.batch.audit().then(||sizes(infcx))}
                    };
                    self.stats[2] += o.predicate.has_non_region_infer() as u64;
                    if !self.batch.audit() {
                        facts.apply(infcx, o.cause.span);
                        return Ok(GoalEvaluation {
                            goal,
                            certainty: Certainty::Yes,
                            has_changed: HasChanged::No,
                            stalled_on: None,
                        });
                    }
                    pending = Some((goal, facts));
                }
            }
        }
