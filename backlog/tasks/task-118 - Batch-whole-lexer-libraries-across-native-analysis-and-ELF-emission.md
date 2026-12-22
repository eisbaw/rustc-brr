---
id: TASK-118
title: Batch whole lexer libraries across native analysis and ELF emission
status: To Do
assignee: []
created_date: '2026-12-22T05:22:00Z'
labels:
  - research
  - wave11
  - native
  - scheduling
dependencies:
  - TASK-116
priority: high
ordinal: 121000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-wide to extend the eight-unit grouped iterator schedule to full LPB1 inputs. Replace serial stage and export work where profiles justify it. Start with the typed control and keep a resolved path distinct. No change to source language or downstream ABI.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Run unmodified, changed and invalid modules in one context. Match single-unit controls including diagnostics, complete terminal ELF and at least one stock caller. No mixed artifacts or intermediate host queries. Force rejection of exchanged valid replies. Distinguish block activity from kernel lifetime.
- [ ] #2 Measure widths 1, 2, 4 and 8 against identical-kernel serial GPU, per-unit streams and matching CPU pool. Include staggered arrivals, first-ready to publication wait and tails, memory and transfers. Separate device clock replays. Report first tested win against each or none, and actual Cargo readiness. Compare width one with the same CPU service.
<!-- AC:END -->
