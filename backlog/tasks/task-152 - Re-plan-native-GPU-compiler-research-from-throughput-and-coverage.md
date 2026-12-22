---
id: TASK-152
title: Re-plan native GPU compiler research from throughput and coverage
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T09:27:00Z'
updated_date: '2026-12-22T10:12:00Z'
labels:
  - research
  - wave16
  - planning
dependencies:
  - TASK-151
priority: high
ordinal: 155000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Planning only. Re-invoke phase2-backlog-snowball from PRD.md, TESTING.md, Hyp measurements and Backlog notes. Continue native GPU development toward 10x clean wall latency. Leave both WebAssembly tasks paused.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Plan only what the data supports, including genuine Cargo delivery, hardening and the next planning handoff while experimental.
- [x] #2 Record parallel reviewer feedback, negative controls and user priority checkpoint. Preserve blocked work with precise prerequisites.
<!-- AC:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
TESTING.md and TASK-154 through TASK-159 plan the next experimental wave alongside TASK-153. E-9e2d9aaa gives a host-link bottleneck and real output regression. Architecture, tooling and QA reviewed the plan in parallel. Added exact toolchain and loaded allocator checks, isolated runtime, identical object and GNU controls, real panic Drop variant, fresh checkout, separated lexer and consumer effects, mode switches and an explicit rejection route. Priority checkpoint sent for GPU linking versus quality or metadata. Keep TASK-149 and earlier parity work open. No WebAssembly changes.
<!-- SECTION:FINAL_SUMMARY:END -->
