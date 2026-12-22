---
id: TASK-121
title: Run the original lexer acceptance journey from a clean checkout
status: In Progress
assignee:
  - '@codex'
created_date: '2026-12-22T05:22:00Z'
updated_date: '2026-12-22T06:09:00Z'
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
- [ ] #1 Follow the documented Nix shell and Just workflow from a clean checkout. Build the unchanged package and stock callers, change implementation and public API, verify no-op, failures, recovery, provenance and equivalence to a clean edited reference. Require one recipe with fork restore, hashes, compiler flags, cache state and dispatch inventory.
- [ ] #2 Profile fresh and steady GX10 release builds with pristine, disabled and matched CPU controls. Report generated run time, throughput, overlap and the remaining critical path to 2x. Keep coverage gates open unless all original conditions pass. Use identical launchers across process lifetimes and identical primed states across edits. Recheck the width-one worker against the same CPU service after integration.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Use the explicit partial-control branch after TASK-119 E-ba4b4836 and TASK-120 E-0a5c1a13. Test the completed single-library service with identical launcher and process pool topology on fresh and steady requests. Use E-afac205b independently for ready work across units. H-79f81573. Preserve original parity and TASK-073 admission checks.
<!-- SECTION:NOTES:END -->
