---
id: TASK-105
title: >-
  Reduce host launch and publication overhead in a persistent native compilation
  path
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T02:45:00Z'
updated_date: '2026-12-22T03:11:00Z'
labels:
  - research
  - wave9
  - performance
  - rustc
dependencies:
  - TASK-102
priority: high
ordinal: 108000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/iterator-driver move repeated process setup and file handoffs out of the selected Cargo hot path. Use the fork and native CUDA context across requests with fresh sessions and no reused compiler answers. Charge all host work including any remaining adapter, encoding and linking.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Show fresh work on original, edited, failed and repaired builds and correct freshness. Validate host provider boundaries and reject crossed responses. Separate one-time initialization from the full first build.
- [x] #2 Measure against TASK-102 and matched CPU including release latency distributions, trace-based attribution and executable runtime. Report failures and remaining host work.
- [x] #3 Bind request identity to compiler, sysroot, worker, input and nonce. Reject an already running stale service after input changes. Charge startup through the first linked build separately from steady state.
- [x] #4 Repeat the closure edit and revert in an isolated Cargo path copy. Require fresh dispatch, changed executed result, changed native text beyond nonce and clean stock equivalence.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-58f60964-f641-4bbc-9263-8f57a79d18d1. Try resident rustc sessions on both sides of the existing CUDA iterator. Record cold and reused Cargo costs, fresh session and artifact evidence, failure isolation and crossed requests. Compare with matched control and stock.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
If the iterator blocks, use TASK-099 first_token for independent preliminary measurements by recording the blocker and changing the dependency through the CLI. Keep iterator acceptance open.

E-837e1995 persistent worker 1.404 ms inside service 3.119 ms while wrapper worker command 29.16, host export 77.44 and encoding 69.07, CUDA Cargo total 482.15 ms. Check fresh driver sessions using the same stage0/rustc_private setup as lexer-infer/infer_check.py. E-6e791c70 whole selected unit removal ceiling 1.87x.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-72665bbf restored driver configuration. E-4b23f784 verified 3 warm pairs and cold totals. 282 vs 499 ms steady-state median clean release, stock 379 and matched CPU 314. First build 547 ms. The combined process changes have a measured benefit. GPU work alone is slower, program is 5× slower. No suite claim. Verified exact helper profile separately and stale worker and crossed response refusals.
<!-- SECTION:FINAL_SUMMARY:END -->
