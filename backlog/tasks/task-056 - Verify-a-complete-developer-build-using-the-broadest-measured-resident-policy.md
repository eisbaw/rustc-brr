---
id: TASK-056
title: Verify a complete developer build using the broadest measured resident policy
status: To Do
assignee: []
created_date: '2026-12-21T10:41:00Z'
updated_date: '2026-12-21T10:43:00Z'
labels:
  - wave4
  - whole-crate
  - journey
  - confirmation
dependencies:
  - TASK-054
  - TASK-055
  - TASK-055.01
  - TASK-055.02
priority: high
ordinal: 57000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/source-confirmation. Freeze the strongest supported policy and declare unsupported modes before confirmation. Run from a fresh checkout with Nix and Just through Cargo build, native execution and edits. Keep the existing five-workload contract.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Run TESTING.md with at least ten balanced pairs, all five packages, cold and persistent workers, matched CPU controls, sizes, quality, memory, no-ops and edits. Report command, coverage, wall times, 95% intervals and every rejection in Hyp.
- [ ] #2 For clean and dirty selected units require fresh physical receipts, real native ownership and no answer cache. For fresh units and no-ops require zero submissions even when Cargo replays stderr. Count metadata-only requests separately. Missing dispatch or duplicated GPU and CPU bodies must invalidate a sample.
- [ ] #3 Hold the 2× and 1.05 gates fixed across cold and warm runs with the same preregistered contender. Count full service lifetime for the primary ratio. Report configuration comparisons when no equivalent flat CPU is available. Keep raw source throughput and burst diagnostics separate.
<!-- AC:END -->
