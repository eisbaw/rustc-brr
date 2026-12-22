---
id: TASK-170
title: >-
  Keep Cargo compilation requests in a native worker through Rust publication
  and linking
status: To Do
assignee: []
created_date: '2026-12-22T12:32:00Z'
updated_date: '2026-12-22T12:33:00Z'
labels:
  - research
  - wave19
  - cargo
  - residency
dependencies:
  - TASK-167
priority: high
ordinal: 173000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-native. Replace per-crate Python processes in the measured path with a compiled Cargo driver and lifetime-scoped service. Reuse initialized host compiler infrastructure only. Run all four real invocations, including original lexer projection, dependency metadata and final GPU link, with fresh source identities. Count actual remaining rustc starts. Never precompile an application dependency.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Record fresh Cargo through-exit, first dispatch to first request, service intervals, publication and executable path on GX10 against 94bce4b, unwrapped stock, the same discovery rules and matching CPU. Separate cold and steady. Count loaded tools, bytes, remaining host operations and all excluded setup.
- [ ] #2 Verify imports, diagnostics, fresh identities, no stale executable, two clients, invalidation and restart. Inject a failed producer and require independent progress and repair without silently invoking stock.
- [ ] #3 Isolate per-invocation compiler state including arguments, working directory, environment, diagnostics and dep-info. Cancel one active client, reject partial artifacts, and verify independent sibling progress and successful reuse after reset. Compute remaining time against the paired tenfold budget.
- [ ] #4 Bind each fresh invocation to its own source and artifact hashes. Deliberately cross receipts between two live clients and require rejection without corrupting either valid output.
<!-- AC:END -->
