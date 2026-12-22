---
id: TASK-171
title: Compile the original lexer source into the resident device analysis pipeline
status: To Do
assignee: []
created_date: '2026-12-22T12:32:00Z'
updated_date: '2026-12-22T12:33:00Z'
labels:
  - research
  - wave19
  - native
  - source
  - lexer
dependencies:
  - TASK-167
priority: high
ordinal: 174000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-source. Remove the host-generated per-source query packet from the measured original lexer build. Follow the pinned lib.rs, cursor.rs, unescape.rs, module structure, scopes, patterns, lifetimes, closure capture and derives through the device pipeline. Feed stock answers only to a comparison tool. Keep an explicit rejection frontier.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Require a source-only upload plus identified toolchain and dependency facts. Trace all 74 owners and original definitions by path and span. Include edits changing identities and control flow, derive obligations, bad loans and wrong imports. Compare diagnostics and compiled stock callers against the reference. Quantify remaining gaps under TASK-067, TASK-115 and TASK-149.
- [ ] #2 Measure host and GPU costs through the terminal response and any remaining metadata work. No invented declarations, fixture-specific answers or hidden host queries. Preserve negative results and unimplemented scope.
- [ ] #3 Separate raw admission from host publication. Inventory each host fact and prohibit per-source syntax, resolution or typing inputs even in warm services. Keep TASK-067, TASK-115 and TASK-149 open until their own gates pass. If rejected record first failure, accepted and blocked owner counts and a reproducer.
- [ ] #4 Allowlist source-independent toolchain facts and identified dependency facts. Disable host queries and remove precomputed packets. A novel edit must change device output. The 74-owner inventory applies only to original source. Compare edited inventories to their independent stock equivalents.
<!-- AC:END -->
