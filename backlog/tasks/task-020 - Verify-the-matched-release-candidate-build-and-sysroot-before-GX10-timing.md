---
id: TASK-020
title: Verify the matched release candidate build and sysroot before GX10 timing
status: Done
assignee:
  - '@identity'
created_date: '2026-12-20T19:51:00Z'
updated_date: '2026-12-20T20:00:00Z'
labels:
  - hardening
  - measurement
dependencies: []
priority: high
ordinal: 20000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
At bb9ade8 control.py checks control source, build settings and sysroot but candidates/crate-batch/measure.py manifest accepts a different candidate driver at the same fork pin. QA reproduced the missing check using two candidate hashes. No finding that GX10 actually ran a dev binary. Close the verification gap before relying on future timings.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Add just candidate to build the separate pinned performance checkout with control.BUILD in the Nix dev shell. Reject config/flag overrides and source drift. Capture the build command, source identity before and after, stage 1 sysroot and compiler identity. Keep incremental developer builds separate.
- [x] #2 Use the verified candidate identity before candidate timing. Reject same-revision driver or sysroot edits, source or settings drift and missing records in regression tests. Retain the control checks and prove the registered GX10 build passes.
- [x] #3 Update replay instructions, clarify the distinction between historical measurements and current guarantees in docs and verify a linked timing run against the new gate on GX10.
- [x] #4 Allow an explicitly specified CPU affinity for native execution only in linked.py and capture it. Use a single permitted CPU in the verification run to avoid mixing GX10 core classes as observed in TASK-015. Preserve unpinned default and unchanged compilation affinity.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Reproduce acceptance of a changed driver with a temporary stage 1 fixture. Share control build settings and source validation, register a separate fork identity after successful bootstrap and enforce it in candidate timing. Add execution-only affinity and verify a linked GX10 run on CPU9.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
RED using a temporary stage 1 fixture. The old manifest accepted a changed driver at fixed revision. After integrating the build record, local just test passed 9 tests. Architecture review exposed seven more environment overrides in bootstrap. New subtests failed all seven, then passed after rejecting the bootstrap shim and Cargo flags. The invalid runtime CPU check exited 2 before benchmarking.

Keep the release checkout clean and fast-forward to the GX10 development fork after each fork commit. Run just candidate before candidate timing, then call batch.manifest. The developer build stays incremental. Run just test in the local parent Git checkout. The rsynced GX10 root has no parent Git history.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Added just candidate, release identity enforcement and execution-only CPU affinity. GX10 just candidate and just linked --runtime-cpu 9 passed at 44461bb14. Re-registration and manifest checks after environment hardening returned identical hashes. E-b68ede73 retains all samples. Both fixed-core native runtime bounds pass. Build intervals still include one. QA just e2e exit 0 and just test 9/9. QA and architecture both GO after correcting the initial bootstrap override gap.
<!-- SECTION:FINAL_SUMMARY:END -->
