---
id: TASK-097
title: Infer the nine-body escape graph from resolved Rust declarations on CUDA
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T01:50:00Z'
updated_date: '2026-12-22T02:32:00Z'
labels:
  - research
  - wave8
  - native
  - analysis
  - frontend
dependencies:
  - TASK-092
priority: high
ordinal: 100000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/lexer-infer start from the whole untyped resolved declaration input. Port the original method, obligation, substitution, adjustment and capture decisions for unescape_char and its dependencies. Use this earlier boundary to drive the native backend in one submission. Add declaration inputs if necessary, never host-inferred local answers.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Apply the earlier-input and execution protocols in TESTING.md. Check all nine bodies against independent THIR and the typed compiler including method targets and substitutions. Reject invalid loan, method decoy and mismatched type at the worker. Tripwire host typeck and MIR and forbid prefilled answers.
- [x] #2 Compare on GX10 from compiler launch through resident publication with CPU-equivalent and typed controls. Measure the complete lexer attempt. Keep TASK-067 open until its library criteria pass.
- [x] #3 Supply structural external signatures and relevant trait candidates from declarations where absent in QIN4. Record the first unsupported obligation if blocked. Exclude substitution and selection answers from the input.
- [x] #4 Exercise a valid method edit that changes the selected definition and a valid change to a substitution or capture. Compare changed identities with stock to detect fixed answers.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-e2512793. Resolved QIN4 on the whole release crate, structural schemas for pinned core independent of the call sites. Compare the nine-body inference to offline THIR/typed control, local method choice edit and changed closure capture. Test type mismatch, invalid method and conflicting loan. Measure publication and failure on all roots separately.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
H-e2512793 supported E-94a62fdf. No local inference answers in QIN4. Complete nine-definition native graph on four inputs matched typed control plus stock THIR and execution. Changed method and capture, three matched invalid spans and forbidden provider controls. Warm GPU 1741 µs vs CPU 241, cold compiler to object 335 vs 34 ms. Whole library still refuses EOF_CHAR owner 9. See TASK-099 for extra offline field checks.
<!-- SECTION:FINAL_SUMMARY:END -->
