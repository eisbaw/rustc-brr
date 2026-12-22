---
id: TASK-121
title: Run the original lexer acceptance journey from a clean checkout
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T05:22:00Z'
updated_date: '2026-12-22T06:17:00Z'
labels:
  - research
  - wave11
  - journey
  - cargo
dependencies:
  - TASK-116
  - TASK-118
priority: high
ordinal: 124000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-replay to integrate the measured policy in an isolated checkout and revisit TASK-067, TASK-068, TASK-069 and TASK-115. Keep independent performance and correctness results. Preserve TASK-073 admission criteria. Compare scheduling evidence separately since the frozen graph admits one lexer. If parity is blocked after real attempts, retarget with the CLI to the completed candidates and run their journey explicitly as a partial control. Never mark unmet original checks complete.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Follow the documented Nix shell and Just workflow from a clean checkout. Build the unchanged package and stock callers, change implementation and public API, verify no-op, failures, recovery, provenance and equivalence to a clean edited reference. Require one recipe with fork restore, hashes, compiler flags, cache state and dispatch inventory.
- [x] #2 Profile fresh and steady GX10 release builds with pristine, disabled and matched CPU controls. Report generated run time, throughput, overlap and the remaining critical path to 2x. Keep coverage gates open unless all original conditions pass. Use identical launchers across process lifetimes and identical primed states across edits. Recheck the width-one worker against the same CPU service after integration.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Use the explicit partial-control branch after TASK-119 E-ba4b4836 and TASK-120 E-0a5c1a13. Test the completed single-library service with identical launcher and process pool topology on fresh and steady requests. Use E-afac205b independently for ready work across units. H-79f81573. Preserve original parity and TASK-073 admission checks.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Independent clean GX10 clone 2a7a8705bc, E-752b458f. Both upstream entry policies reached real stock callers, visibility error E0603, recovery, edited clean reference and no-op through the restricted launcher. No full coverage credit. E-0a5c1a13 shows four CPU forwarding bodies and 31 original bodies absent from the archive, E-ba4b4836 still lacks complete place and loan mapping. TASK-073 admission remains closed. Completed the explicitly permitted partial control. H-79f81573 falsified. On 48 clean builds plus edit and refusal controls, fresh GPU 0.740/0.737x and steady 1.402/1.274x vs pristine, 0.949/0.965x matched CPU. Warm generated code 2.034/2.044 times stock runtime. One eligible dependency, no overlap. Holding the rest fixed, even removing its full service interval leaves 14.4/10.4 ms to save for 2x. See E-afac205b independently for ready width.
<!-- SECTION:FINAL_SUMMARY:END -->
