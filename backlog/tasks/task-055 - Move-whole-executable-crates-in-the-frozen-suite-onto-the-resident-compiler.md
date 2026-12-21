---
id: TASK-055
title: Compile the frozen tiny executable and bench_input with the resident compiler
status: To Do
assignee: []
created_date: '2026-12-21T10:40:00Z'
updated_date: '2026-12-21T10:43:00Z'
labels:
  - wave4
  - whole-crate
  - compiler
  - coverage
dependencies:
  - TASK-052
  - TASK-053
priority: high
ordinal: 56000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/source-programs to compile an ordinary executable crate through native program entry and calls into the standard library. Include the bench_input library and its type and value metadata under the frozen release settings. Use a single indexed GPU submission per selected crate. Preserve host expansion and linkage costs as separate measurements.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Verify the unchanged tiny binary and independent valid, parse-error and panic cases against stock. Account for all native definitions, program entry, reachable specializations and imported symbols. Require device-derived provenance for bench_input::BIAS and its type, with no fabricated native receipt for a constant-only library.
- [ ] #2 Reject missed submissions or a substituted CPU body. Keep resolved and raw-source entry points distinct. Record GX10 source ownership, measured critical path, generated quality and ceiling including CPU work in Hyp.
<!-- AC:END -->
