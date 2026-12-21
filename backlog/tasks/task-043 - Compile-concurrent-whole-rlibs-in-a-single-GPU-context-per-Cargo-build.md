---
id: TASK-043
title: Compile concurrent whole rlibs in a single GPU context per Cargo build
status: To Do
assignee: []
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T00:27:00Z'
labels:
  - wave3
  - whole-crate
  - parallel
  - crates
dependencies:
  - TASK-042
priority: high
ordinal: 43000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
E-83f57a17 records a 360 ms cold rustc compile and 0.184 ms of kernels in a separate replay. Amortize initialization across complete resident crate pipelines with candidates/whole-batch. Schedule independent units when ready, preserving dependency releases. One request per entire crate with no CPU callbacks or cached native answers.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Run independent actual crates concurrently and serialized, plus a dependent graph. Match native outputs and stable object bytes, preserve request identity with failed neighbors and verify cold restarts. Demonstrate overlap using correlated device timestamps or report its absence.
- [ ] #2 Measure natural Cargo overlap, per-grid sizes, batch fill, queue wait, memory and elapsed cost including startup and shutdown against one process per library. Record warm results separately in Hyp.
- [ ] #3 The frozen pair is dependency-ordered. Use an additional Cargo graph with independent pinned unicode-ident and adler2 libraries for simultaneous submissions, with comparable panic and optimization settings. Keep it outside suite timing. Compare to deliberately serialized execution and report natural overlap separately.
<!-- AC:END -->
