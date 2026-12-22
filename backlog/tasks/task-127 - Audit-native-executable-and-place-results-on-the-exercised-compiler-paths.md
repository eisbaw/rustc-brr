---
id: TASK-127
title: Audit native executable and place results on the exercised compiler paths
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T06:26:00Z'
updated_date: '2026-12-22T07:30:00Z'
labels:
  - research
  - wave12
  - audit
  - hardening
dependencies:
  - TASK-126
priority: high
ordinal: 130000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Check the actual new native paths and timing controls after testing. If integration fails, audit the last exercised candidates after documenting the precise dependency change with Backlog.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Verify isolated failure, ABI and unwind behavior, mixed outputs and independent location mutations. Replay relevant CUDA sanitizers outside the timing series, audit recorded comparisons and repair reproduced defects.
- [x] #2 Check Hyp judgments and artifact hashes, task graph and documentation with independent QA and architecture review.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Audit the TASK-124 per-CGU manifest and link inputs for missing, duplicate or stale symbols and unexpected LLVM ownership, including unwind and cleanup.

Audit the recorded programs E-f019ebe8, original locations E-d45d2ab8 and clean edits E-6ad3d8eb. Include live mixed recovery with code and loan controls under instrumentation.

H-126ab06a E-bdf4cc47. Nix just compiler-audit reproduced all three executable manifests, linked archive hashes and unwind paths, 11 place graphs, 262 build attempts and 252 requests. Seven executable corruptions rejected, two independent loan mutations rejected. Bound mask bit before shifting. On GX10 just compiler-device-audit passed 12 sanitizer runs including dependency and borrow refusal and recovery. Truncated GPU7 input failed in client framing. No proof for LLVM-elided symbol mappings. QA and architecture GO after independent evidence review.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
All twelve CUDA instrumentation trials and four offline checks passed on the pinned artifacts. Hyp check and Nix just research-audit verified 1153 records, 230 data hashes, 94 documents and the 129-task DAG. All 117 hypotheses have judgments. 89 supported, 24 falsified, three weakened, paused WebAssembly JIT inconclusive. The two WebAssembly tasks remain paused.
<!-- SECTION:FINAL_SUMMARY:END -->
