---
id: TASK-118
title: Batch whole lexer libraries across native analysis and ELF emission
status: Done
assignee: []
created_date: '2026-12-22T05:22:00Z'
updated_date: '2026-12-22T05:30:00Z'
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
- [x] #1 Run unmodified, changed and invalid modules in one context. Match single-unit controls including diagnostics, complete terminal ELF and at least one stock caller. No mixed artifacts or intermediate host queries. Force rejection of exchanged valid replies. Distinguish block activity from kernel lifetime.
- [x] #2 Measure widths 1, 2, 4 and 8 against identical-kernel serial GPU, per-unit streams and matching CPU pool. Include staggered arrivals, first-ready to publication wait and tails, memory and transfers. Separate device clock replays. Report first tested win against each or none, and actual Cargo readiness. Compare width one with the same CPU service.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Compare grouped full LPB1 publication with same-kernel serial and per-unit streams, and matching CPU pools. Keep the Cargo width-one result as a distinct boundary.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-afac205b falsifies H-d94f57ff. Both QIN4 and QIN5 reached eight modules simultaneously across all device stages. Grouped median 8.014/4.199 ms vs single stream 48.445/23.483, independent streams 15.577/6.897, CPU pool 3.744/2.212. Same GPU algorithm at width one. First distinct lower grouped medians vs GPU controls at width two, typed slower than streams at four. Initial typed apparent CPU win not replicated on fast cores, no reliable crossover. Ignore legacy first_win for equivalent GPU labels, corrected postprocessing recomputed on archived values. Cold 8 rlib publication 420 and 428 ms vs CPU 74 and 87. Staggered wait, E0499 mixed unit, complete inputs, traces, 32 consumer results and invalid swapped replies checked. No eligible overlap in the four-unit Cargo graph.
<!-- SECTION:FINAL_SUMMARY:END -->
