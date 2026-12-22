---
id: TASK-151
title: Audit GPU throughput and native consumer coverage
status: To Do
assignee: []
created_date: '2026-12-22T09:27:00Z'
updated_date: '2026-12-22T09:28:00Z'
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
- [ ] #1 Require fresh builds, distinct workers, real overlap, matching optimization inputs, selected artifacts, semantic edits, stack cleanup, error isolation and timing boundaries. Reject deliberate attribution and identity errors.
- [ ] #2 Compare the cold and persistent results with matched multicore CPU and stock. Check the program runtime budget and any lost coverage. Report eligible work and remaining CPU barriers. Keep the frozen denominator.
- [ ] #3 Require the completed throughput screen plus evidence of TASK-148 and TASK-149 attempts or documented blockers, and TASK-150 when admitted. Audit exact artifact paths, worker hashes, independently primed edits, timing and both metadata kinds. Verify serialization where dictated by dependencies. Preserve extra keys as differences.
<!-- AC:END -->
