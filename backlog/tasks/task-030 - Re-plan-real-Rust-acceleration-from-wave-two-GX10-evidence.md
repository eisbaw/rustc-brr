---
id: TASK-030
title: Re-plan real Rust acceleration from wave two GX10 evidence
status: Done
assignee:
  - '@codex'
created_date: '2026-12-20T21:54:00Z'
updated_date: '2026-12-21T00:27:00Z'
labels:
  - wave2
  - planning
  - research
dependencies:
  - TASK-029
priority: high
ordinal: 30000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Re-plan task, no feature code. Re-invoke phase2-backlog-snowball using PRD.md, TESTING.md, Hyp results and this wave’s notes. Select the next research wave by measured critical path, recording deferred work separately from the completed current wave. Planning ahead of evidence risks false confidence.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Update TESTING.md with lessons and record a Hyp assessment of the viable designs. File testable next-wave tasks in Backlog with explicit dependencies and a re-plan task unless the scope is now firm. Keep the next wave separate for subsequent execution.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Reassess the compiler boundary from GX10 inventory, program quality and whole-library measurements. Update TESTING.md, record the schedule replay and assessment in Hyp, file and independently review one experimental wave of complete compiler stages for subsequent execution.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-037. See H-a0e4ab22 and D-0af1e453. The new GPU3 path got the full stateful library in one upload, but 335 of 351 MIR ops were in one function. Only four of 13 lowering CTAs are functions. Cold direct rustc 359.64ms versus 42.84/44.43ms LLVM, 183552ns device across four kernels in separate trace. Consumer including oracle 128.23ms versus 14.33/20.95ms. Plan larger resident batches, within-function device work and memory-aware register allocation or forwarding across blocks, preserving pointer writes, alias ordering, assertions and actual runtime quality measurements. Do not mix the existing immutable early optimizer into GPU3 until memory effects are explicit.

E-5420b159 and D-216c24af recompute the instrumented schedule at 1.597× with free MIR and backend events and 2.204× including type_check_crate. A-69cce816 keeps H-ca89e765 weakened. No measured 2× result. Updated TESTING.md in 9ddd9aa. Replanned one experimental wave, TASK-038 through TASK-047, for separate execution. No external protocol freeze or migration. The typed optimizer, generic specialization and actual dependency coverage build on device register allocation. The independent HIR experiment can proceed alongside the Cargo work. Both feed hardening.

Parallel QA, architecture and tooling review found that explicit inline attributes and the ASCII-only frozen input could hide wrong CPU execution. Added native root and caller inventories, an untimed Unicode invocation and bypass mutation. Added unwind proof, multi-crate dispatch receipts, activation invalidation, an independent overlap graph and device-originated diagnostic checks. Require separate CPU attribution, cold teardown and selected-work bounds. Final GO from all three. Local just e2e and just test 31/31 exit 0. Hyp check 247 objects, corrected capture SHA and interval replay verified.
<!-- SECTION:NOTES:END -->
