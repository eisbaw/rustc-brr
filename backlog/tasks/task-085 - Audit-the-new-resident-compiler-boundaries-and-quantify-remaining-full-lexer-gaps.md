---
id: TASK-085
title: >-
  Audit the new resident compiler boundaries and quantify remaining full-lexer
  gaps
status: To Do
assignee: []
created_date: '2026-12-22T00:11:00Z'
updated_date: '2026-12-22T00:22:00Z'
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
- [ ] #1 Demonstrate an incorrect native result, stale dependency, and forced hidden provider are detected. Fix verified defects. Recheck controls, documentation and timing commands. Record unsupported cases and retest changed Hyp claims.
- [ ] #2 Run the unmodified lexer through each available boundary and account separately for body coverage, active definitions, stock importability and observed cost. Compare measured packing and startup on the critical path to the four-crate 10.12 ms replay budget as a bound. Link missing work and schedule limits to TASK-067 through TASK-069.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-080 architecture review suggested a boundary exercise with 256 indexed bodies and repeated imports across several bodies, and a shared capacity constant for layout and reader. Validate rejection beyond the bound. Further hardware wins must compare against parallel CPU as well as serial CPU (H-e1479a3b).
<!-- SECTION:NOTES:END -->
