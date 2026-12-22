---
id: TASK-085
title: >-
  Audit the new resident compiler boundaries and quantify remaining full-lexer
  gaps
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T00:11:00Z'
updated_date: '2026-12-22T01:03:00Z'
labels:
  - research
  - wave6
  - hardening
  - review
dependencies:
  - TASK-080
  - TASK-082
  - TASK-084
priority: high
ordinal: 88000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Consolidate review in this task. Audit deferred findings, GPU synchronization, bounds and mixed dependency identities, lifetime and projection joins, host metadata ownership, stock ABI and benchmark denominators. Keep the tests small. Reserve broad confirmation for a credible contender. If a prerequisite is empirically infeasible, retain its failed criteria and evidence. Use backlog task edit --add-label deferred for that work and affected descendants. After exhausting independent paths use backlog task edit TASK-085 --dep with the completed delivered prerequisites (TASK-078 if none). Record the reason before reviewing delivered work and releasing the planning task. A slowdown alone is a valid screen.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Demonstrate an incorrect native result, stale dependency, and forced hidden provider are detected. Fix verified defects. Recheck controls, documentation and timing commands. Record unsupported cases and retest changed Hyp claims.
- [x] #2 Run the unmodified lexer through each available boundary and account separately for body coverage, active definitions, stock importability and observed cost. Compare measured packing and startup on the critical path to the four-crate 10.12 ms replay budget as a bound. Link missing work and schedule limits to TASK-067 through TASK-069.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Use H-569a0d38 to check 256 bodies with alternating real imports and 257 refusal. Combine with E-3286aff6 failures, corrected E-b8c105bf guards, E-23be38d7 incorrect code mutation, and fresh full-lexer coverage and host-query checks. Quantify remaining costs at each boundary.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-080 architecture review suggested a boundary exercise with 256 indexed bodies and repeated imports across several bodies, and a shared capacity constant for layout and reader. Validate rejection beyond the bound. Further hardware wins must compare against parallel CPU as well as serial CPU (H-e1479a3b).

E-e9b4269b external candidate scope covers the observed typed choices, not general method search. F-51cd94ce independent candidate-site and operand mutations are in replay.py. Module lookup for debug paths is a potential CPU cost. visible_parent_map took 4825 µs including 386 module_children queries (3605 µs nested). Check canonical def paths without user-visible reexport lookup while retaining names and definition identities.

Architecture review found invalid by-ref bindings and refutable @ subpatterns got through the new QIN4 scalar library. E-2b96ce07 records the failing 2 × 2 release probes and stock E0308 and E0005. Reject tag >2 and nonempty subpatterns at the shared binder and reject a type in initializer position. The stock compiler writes dep-info before checking these bodies. Revised harness enforces this distinction. H-74b2c011 profiles canonical paths as an independent host-cost candidate.

E-e0c7fb3a frozen four-unit Cargo graph clean and edited attempts. HIR4 selected library refuses the 2018 lexer before dispatch. Verify the supported edit controls separately from the graph failure. E-0559509c same-path executable swap detection belongs to the harness.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-20893f14 256 body bound, 2 alternating external symbols, all 2048 results per policy, all six 257 refusals. Untrusted corruption and 256 distinct imports not tested. E-3286aff6 issue reproduction, E-b8c105bf verified fixes, E-23be38d7 deliberate incorrect result detected on 35 rows. E-8a5980c4 revised HIR4 stale body and declaration rejects, forbidden mir_built, all lexer controls, active inventory and 10.12 ms replay bound. None of the early cuts publish a full library. 15/67 roots accepted somewhere, 136/2190 Expr under them. Post-MIR backend emits 86 definitions, stock caller E0514. Keep 067–069 incomplete and 073–076 deferred.
<!-- SECTION:FINAL_SUMMARY:END -->
