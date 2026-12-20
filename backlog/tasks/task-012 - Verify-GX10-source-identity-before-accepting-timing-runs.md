---
id: TASK-012
title: Verify GX10 source identity before accepting timing runs
status: Done
assignee:
  - '@control'
created_date: '2026-12-20T18:23:00Z'
updated_date: '2026-12-20T18:39:00Z'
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
- [x] #1 Compare intended and remote source manifests including tracked edits, new files, removals and relevant submodule pins. Exclude build caches and results.
- [x] #2 Reject a controlled stale input and a mismatched edit. Record the verified fingerprint with every run.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Compute independent source fingerprints from the intended and remote checkout. Require exact agreement at build and measurement preflight. Exercise stale inputs and mismatched edits.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Ignore the top-level fork build directory and Python caches. Validate initialized library/backtrace against its pin even where the local checkout is uninitialized. Compute the local pin before publishing via an atomic remote rename.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The isolated control rebuild and callable preflight now require matching working source, corpus and tool identities. GX10 just pin-inputs from local and just preflight on remote passed, exit 0. Controlled stale untracked file, mismatched tracked edit and deletion each raised GX10 fork differs in a temporary Rust repository. Mutation driver exited 0 after confirming all three rejections. Attach returned JSON to the TASK-003 run and reference its fingerprints per sample.
<!-- SECTION:FINAL_SUMMARY:END -->
