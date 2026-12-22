---
id: TASK-086
title: >-
  Re-plan the native compiler from measured coverage and successful library
  costs
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T00:11:00Z'
updated_date: '2026-12-22T01:06:00Z'
labels:
  - research
  - wave6
  - planning
dependencies:
  - TASK-085
priority: high
ordinal: 89000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Planning only. Re-invoke phase2-backlog-snowball with PRD.md, TESTING.md, Hyp results and this wave’s notes. Select the next coherent native region from full-lexer missing results, Cargo latency, real concurrency and generated program quality. Write no implementation. If a keystone fails, preserve its open acceptance criteria and use the measured blocker for an early review and re-plan of the delivered surfaces. Use the dependency correction in TASK-085 before taking the early branch.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Update the testing protocol and review one dependency-ordered wave with explicit oracles, journeys and final hardening. Include another self-describing planning handoff while experimental. Preserve the prerequisite for the deferred itertools and metadata expansion. Keep execution separate.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Use E-8a5980c4, E-20893f14 and E-23be38d7. Plan one testable native wave targeting broad region coverage, stock importability and startup. Retain the failed early cuts and conditional expansion.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Planned TASK-087–093. The measured union covers only 136/2190 expressions, 222 method sites outside. Stock clients reject the successful post-MIR backend by default. Keep the two paths independent, stock imports and real Cargo on one, single typed input, whole-module lowering and native execution on the other. Preserve prerequisites for 073–076. Phase 2 architecture, QA and tooling GO after fixes to projection identity, phase-specific MIR accounting, real call traps, fresh unit nonces and separation of the two edits. No implementation here.
<!-- SECTION:FINAL_SUMMARY:END -->
