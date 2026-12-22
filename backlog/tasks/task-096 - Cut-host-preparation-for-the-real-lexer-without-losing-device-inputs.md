---
id: TASK-096
title: Cut host preparation for the real lexer without losing device inputs
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T01:50:00Z'
updated_date: '2026-12-22T02:15:00Z'
labels:
  - research
  - wave8
  - performance
  - rustc
dependencies:
  - TASK-092
priority: high
ordinal: 99000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/lexer-packing profile the CPU portion of QIN5 and QIN4. Prototype a fast path that removes actual measured work and feeds native execution directly. Choose options from provider and projection timings. Keep Nix for tools and the existing incremental bootstrap for development.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Compare selected inputs and execution after the change with the unchanged typed graph on the same sources. Require fresh identity and forbidden-provider controls, check both source variants and a dependency mutation. Do not silently drop facts.
- [x] #2 Measure process, packing, transfer and total region latency on GX10 with paired release compilers. Account for residual CPU stages and the earlier whole-graph budget. Keep a negative if the candidate is slower.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-75023ac0. E-e8e6d742 shows canonical declarations alone do not help typed input. Cache duplicate renderings and avoid visible-parent discovery throughout typed packing, instrument preparation phases. Preserve decisions on trusted paired inputs, check both workers and actual emitted bytes, compare QIN4 and QIN5 in named controls.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
H-75023ac0 supported E-0c8ba15a incl wall96.py. GX10 20a847990 fast canonical cached QIN5 prepare down 18.96% and 19.18%, same numeric facts, CPU LIR and executed GPU/CPU objects, guard failures verified. Direct cold original and edited fast compiler through CUDA object still 354 and 360 ms, CPU typeck provider cost 14.8 ms. Does not change the earlier negative whole-graph typed budget even at free replacement.
<!-- SECTION:FINAL_SUMMARY:END -->
