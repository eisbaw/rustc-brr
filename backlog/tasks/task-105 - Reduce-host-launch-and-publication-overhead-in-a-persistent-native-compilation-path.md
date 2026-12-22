---
id: TASK-105
title: >-
  Reduce host launch and publication overhead in a persistent native compilation
  path
status: To Do
assignee: []
created_date: '2026-12-22T02:45:00Z'
updated_date: '2026-12-22T02:47:00Z'
labels:
  - research
  - wave9
  - performance
  - rustc
dependencies:
  - TASK-102
priority: high
ordinal: 108000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/iterator-driver move repeated process setup and file handoffs out of the selected Cargo hot path. Use the fork and native CUDA context across requests with fresh sessions and no reused compiler answers. Charge all host work including any remaining adapter, encoding and linking.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Show fresh work on original, edited, failed and repaired builds and correct freshness. Validate host provider boundaries and reject crossed responses. Separate one-time initialization from the full first build.
- [ ] #2 Measure against TASK-102 and matched CPU including release latency distributions, trace-based attribution and executable runtime. Report failures and remaining host work.
- [ ] #3 Bind request identity to compiler, sysroot, worker, input and nonce. Reject an already running stale service after input changes. Charge startup through the first linked build separately from steady state.
- [ ] #4 Repeat the closure edit and revert in an isolated Cargo path copy. Require fresh dispatch, changed executed result, changed native text beyond nonce and clean stock equivalence.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
If the iterator blocks, use TASK-099 first_token for independent preliminary measurements by recording the blocker and changing the dependency through the CLI. Keep iterator acceptance open.
<!-- SECTION:NOTES:END -->
