---
id: TASK-151
title: Audit GPU throughput and native consumer coverage
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T09:27:00Z'
updated_date: '2026-12-22T10:08:00Z'
labels:
  - research
  - wave16
  - hardening
  - audit
dependencies:
  - TASK-145
  - TASK-147
priority: high
ordinal: 154000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Independently replay the strongest runs from this wave. Include TASK-150 when admitted, otherwise preserve the failed integration and last functioning real Cargo control. Review architecture and QA in parallel. Reconcile all Backlog and Hyp records. Run after TASK-147, TASK-148 and TASK-149 attempts. If admitted require their completed screens including the clean Cargo journey before signing off. Audit blockers if a feature remains open.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Require fresh builds, distinct workers, real overlap, matching optimization inputs, selected artifacts, semantic edits, stack cleanup, error isolation and timing boundaries. Reject deliberate attribution and identity errors.
- [x] #2 Compare the cold and persistent results with matched multicore CPU and stock. Check the program runtime budget and any lost coverage. Report eligible work and remaining CPU barriers. Keep the frozen denominator.
- [x] #3 Require the completed throughput screen plus evidence of TASK-148 and TASK-149 attempts or documented blockers, and TASK-150 when admitted. Audit exact artifact paths, worker hashes, independently primed edits, timing and both metadata kinds. Verify serialization where dictated by dependencies. Preserve extra keys as differences.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Independently recompute timing, identity, edited dependency and worker counts on retained throughput, release and inline evidence. Include deliberate corruptions. Explicitly identify limits of retained archives.

QA and architecture review caught missing product and program environment ties, stale control omission, coordinated cold startup omission and summary-only kernel durations. Checked exact selected workers, paths and products, FNVs, edit/restore, launch clocks, kernel intervals and diagnostic linker records. Both reviews GO after corrections. Nix just e2e exit zero, 1.61 s, three inputs.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-639f9398 and E-9e2d9aaa support H-64db8a53. just throughput-audit reproduced from freshly extracted Hyp assets. Generated 126 attempts, 4368 outputs, packed warm 64 targets 1.276x CPU4 and 1.355x CPU8, cold behind CPU. Full original-program replay includes TASK-148 path, 378 builds and 406 physical records under TASK-150. Best steady 1.684x stock and 1.020x indexed CPU. CPU dependency preparation, metadata and link still gate the serial lexer to consumer path. Runtime ratio 3.165 misses 1.05. TASK-149 remains open with 43 added keys and 34 missing combined rows. No general suite claim. 138 Hyp judgments including the paused inconclusive JIT, 258 data digests verified.
<!-- SECTION:FINAL_SUMMARY:END -->
