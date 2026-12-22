---
id: TASK-117
title: >-
  Re-plan native GPU compilation after the whole-library and metadata
  measurements
status: Done
assignee: []
created_date: '2026-12-22T03:40:00Z'
updated_date: '2026-12-22T05:22:00Z'
labels:
  - research
  - wave10
  - planning
dependencies:
  - TASK-116
priority: high
ordinal: 120000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Planning only. Re-invoke phase2-backlog-snowball with PRD.md, TESTING.md, Hyp results and the wave 10 Backlog notes. Plan the next wave only to the depth justified by new evidence. Preserve original unfinished obligations and the WebAssembly pause. Write no implementation in this task.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Refresh the test grounding and record reviewed dependency-ordered next tasks, a real user journey and end-of-wave hardening.
- [x] #2 Include another self-describing planning handoff while the project remains experimental. Record reviewer decisions and unresolved risks.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Planning from c43e580. Preserve upstream acceptance gates and the explicit pause on TASK-061/062. E-fda72271 instance mismatch and E-64bfd706 timing determine the next keystones.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Wave 11 TASK-118 through TASK-123 and grounding at 928b6f6. Architecture requested original lifetime diagnostics, shared CFG identity for generic integration, separate rmeta and rlib controls. QA requested switched edges, omitted kills, swapped substitutions, staggered arrivals, crossed replies and bidirectional mismatch accounting. Tooling requested fixed launcher, fresh fork restore, width-one control and matching GPU streams and kernels. Adopted all. TASK-121 admits an explicitly partial journey if a real parity attempt stalls. Scheduling is comparative, unnecessary for single-unit correctness and included in TASK-122. Keep TASK-067 through TASK-069 and TASK-115 open, later expansion gated. No production release or freeze. Priority checkpoint offered.
<!-- SECTION:FINAL_SUMMARY:END -->
