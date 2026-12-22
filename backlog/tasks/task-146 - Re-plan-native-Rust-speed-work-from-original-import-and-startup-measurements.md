---
id: TASK-146
title: Re-plan native Rust speed work from original import and startup measurements
status: In Progress
assignee:
  - '@codex'
created_date: '2026-12-22T08:40:00Z'
updated_date: '2026-12-22T09:26:00Z'
labels:
  - research
  - wave15
  - planning
dependencies:
  - TASK-145
priority: high
ordinal: 149000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Planning only. Re-invoke phase2-backlog-snowball from the PRD, TESTING.md, Hyp results and previous tasks. Prioritize original compiler behavior and leverage against 10x clean wall time. Keep both WebAssembly tasks paused and preserve the frozen suite.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Plan only justified candidates and prerequisites. Include a real Cargo journey and audit.
- [ ] #2 Record the planning review and priority checkpoint. Continue the planning handoff while the project remains experimental.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
If original import is still blocked, preserve the blocked entries and use evidence of the failed admission in the next plan. Repeat TESTING.md grounding and the phase2 review.

E-2b7b7ca3: shorten the untouched client and host work. Original typed and resolved workers account for only 1.44 and 2.56 percent of warm wall. Pursue cross-crate native compilation, worker throughput and stock metadata identity separately.
<!-- SECTION:NOTES:END -->
