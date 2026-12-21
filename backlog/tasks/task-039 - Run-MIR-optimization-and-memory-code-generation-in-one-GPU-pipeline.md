---
id: TASK-039
title: Run MIR optimization and memory code generation in one GPU pipeline
status: To Do
assignee: []
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T00:27:00Z'
labels:
  - wave3
  - whole-crate
  - mir
  - whole-memory
dependencies:
  - TASK-038
priority: high
ordinal: 39000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The two working pipelines diverge where early MIR meets mutable memory. Unify their indexed place, constant, local and control-flow representations in candidates/typed-mir. Carry memory effects into device analysis, retain external calls, panic edges and address-taken locals. Add cross-block value propagation, branch simplification and reductions for constant divisors where proved valid. Avoid an intermediate CPU compiler or late-MIR recompilation.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compile the full previous set from the early MIR cut with the same semantics, including real mutable writes and panic locations. Verify no lost store across aliases, calls or loops with an intentional wrong-code control.
- [ ] #2 Trace one upload through optimization, allocation and native publication with no host reads between. Compare enabled versus disabled device transforms and matched LLVM. Report retained CPU passes, outputs, operation counts, quality and latency in Hyp.
- [ ] #3 Remove the typed path’s blanket abort restriction for the intended release subset. Test unwinding through a generated frame into catch_unwind, with a drop counter, or verify a body-level proof that no panic or call can unwind through it. Reject anything without a valid contract. Empty cleanup lists alone do not prove safety.
<!-- AC:END -->
