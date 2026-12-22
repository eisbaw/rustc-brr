---
id: TASK-092
title: Audit whole-lexer ownership, source identity and native delivery
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T01:05:00Z'
updated_date: '2026-12-22T01:48:00Z'
labels:
  - research
  - wave7
  - hardening
  - review
dependencies:
  - TASK-087
  - TASK-088
  - TASK-089
  - TASK-090
  - TASK-091
priority: high
ordinal: 95000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Consolidate review of delivered wave 7 work, including any deferred findings and integrity risks. Check calibration against E-8a5980c4. If a keystone fails after documented attempts, retain its unmet criteria and evidence. Mark dependent work deferred via Backlog, finish independent paths, record the reason, then use backlog task edit TASK-092 --dep with only completed prerequisites or TASK-085 if none. Do this before early review and planning.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Check illegal host providers, dependency substitutions, changed native output, register pair placement, control-flow and cleanup mutations, device bounds, synchronization and stale worker handling on delivered paths. Fix proven defects and verify controls. Scope trusted inputs and untested limits explicitly.
- [x] #2 Reconcile active ownership and importable native results with the unmodified lexer, timings and 2× and 1.05 goals. Audit Hyp links and commands. Keep TASK-067 through TASK-069 and their conditional expansion open until genuinely satisfied.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Replay native code with CUDA sanitizers, stale identity, framing, projection guard faults and independent stock dependency controls. Mutate cleanup separately. Audit results and compare with frozen coverage and quality gates.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-087 QA. Independently test each dependency with the stock caller on the default ABI, since the current combined E0514 guard detects failure from either. TASK-085 capacity test covers two distinct imports with reuse. Inputs are trusted. Check validation bounds wherever newer projections expand authority.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-c7c61fff confirms independent E0514 for each library and correct outputs after selecting paired ABI, stale GPU worker refusal, four provider and capture guard faults, six MIR corruptions including cleanup, framing controls, identical objects under three CUDA sanitizers. E-d3614b8a covers register pairs, mismatched source/core and all traps. CPU-supplied typed syntax reaches 74 lowered and nine executing bodies in one path. Only the later CPU-MIR path imports as a complete paired library. GPU 3308 µs vs CPU 357 warm on nine, 8.93× slower code. No 2× and 1.05 win. 875 Hyp objects checked, 176 assets verified. 80 assessed, one inconclusive paused JIT. Original acceptance for 067–069 and 073–076 preserved. QA and architecture GO for the trusted frozen inputs.
<!-- SECTION:FINAL_SUMMARY:END -->
