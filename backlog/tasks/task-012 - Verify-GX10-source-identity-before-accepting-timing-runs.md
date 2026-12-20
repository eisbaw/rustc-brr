---
id: TASK-012
title: Verify GX10 source identity before accepting timing runs
status: To Do
assignee: []
created_date: '2026-12-20T18:23:00Z'
labels:
  - baseline
  - gx10
dependencies:
  - TASK-001
references:
  - PRD.md
priority: high
ordinal: 12000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The development sync copies tracked sources without deleting remote files. Matching HEADs can still hide stale or untracked inputs. Integrate this check into TASK-002 and require it before TASK-003 timings.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compare intended and remote source manifests including tracked edits, new files, removals and relevant submodule pins. Exclude build caches and results.
- [ ] #2 Reject a controlled stale input and a mismatched edit. Record the verified fingerprint with every run.
<!-- AC:END -->
