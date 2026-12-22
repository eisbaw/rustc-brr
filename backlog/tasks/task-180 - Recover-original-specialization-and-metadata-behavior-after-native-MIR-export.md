---
id: TASK-180
title: Recover original specialization and metadata behavior after native MIR export
status: To Do
assignee: []
created_date: '2026-12-22T14:00:00Z'
labels:
  - research
  - wave20
  - native
  - abi
  - mir
dependencies:
  - TASK-175
priority: high
ordinal: 183000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-specialization. Resume TASK-149 from E-75e5c435. Compare transformations used by the pinned optimized MIR providers and carry them to the GPU before export. Explain 43 excess keys, 14 parameter attribute discrepancies, changed call multiplicity and allocation or CTFE differences. Do not strengthen any attribute without an equivalent proof.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Use pristine and novel downstream callers from frozen archives. Compare actual substitutions, reachable keys, direct and indirect uses, cleanups, metadata payloads, instances and symbols on both original and edited libraries. Preserve host synthesis traps and reject incorrect rows. Recheck TASK-067, TASK-115 and TASK-149 against remaining gaps.
- [ ] #2 Compare host and device compile cost, generated text, stack, startup and scaled runtime vs matched control on GX10. Require balanced PRD pairs for any program quality claim. Keep unresolved gaps explicit.
<!-- AC:END -->
