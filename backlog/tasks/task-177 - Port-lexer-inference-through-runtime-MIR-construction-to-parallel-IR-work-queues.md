---
id: TASK-177
title: >-
  Port lexer inference through runtime MIR construction to parallel IR work
  queues
status: Done
assignee:
  - codex
created_date: '2026-12-22T14:00:00Z'
updated_date: '2026-12-22T14:59:00Z'
labels:
  - research
  - wave20
  - native
  - cuda
  - mir
dependencies:
  - TASK-175
priority: high
ordinal: 180000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-dataflow. inferOwners and runtimeLocals still run single lanes per owner. Use indexed dependencies, parallel constraint resolution and program-point numbering across the full lexer graph. Keep closures, aggregates, matches, cleanup and repeated type substitutions resident. Compare against both serial and matched CPU schedules.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Preserve diagnostic sites and verify equivalent query results, inferred types, adjustments, places, calls and CFG including multiplicity. Check wrong imports, invalid loans and malformed late dependencies. Require original stock callers and edited behavior on valid inputs. Track actual multi-lane work per phase and the fraction still serialized.
- [x] #2 Profile balanced short screens on GX10. Include launch, scratch, source preparation, final metadata and host gaps. Measure whole request and fresh Cargo across 1 and 8 targets. Distinguish changes in scheduling from changes in accepted IR or generated code.
- [x] #3 Reject swapped, missing or duplicate edges even at constant totals. Demonstrate bounded progress on cycles, full queues, stalled siblings and cancellation before scratch reuse. No block may depend on scheduling another block to finish.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Implement bounded device dataflow within each owner in the existing 25-stage compiler. Target type constraints, adjustments and runtime MIR/CFG construction. Compare against identical serial-per-owner GPU work using independent streams, matched CPU and stock on 1/8 fresh GX10 release builds. Reconcile device facts, edited stock callers and adversarial inputs with the actual worker. Trace lane participation. Separate diagnostic collection from measured builds and record remaining serialization.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-176. E-9437158d measured 21.181 ms inferOwners and 8.089 ms runtimeLocals of 67.777 ms shared-stream active lexer time for eight real Cargo targets. Both stages still launch one lane per owner. Use per-slot worker with no gather wait as the matched CUDA scheduling baseline, keep all other work and pinned outputs constant. Verify actual concurrent IR processing and exclude trace allocator/synchronization effects from wall.

E-c646bced caught duplicate locals in nested boolean branches. Followed earlier aliases in BFS order before writing destinations. E-cc0f1e80 exposed unsupported Add in callback range import. Release bb62a74db passed the same test. Use just lexer-dataflow on pinned GX10. E-8f960813 supports H-2e4f6f9f narrowly. 1337a6aa2 uses one warp per owner in three stages. Exact facts vs serial GPU on ten inputs. Original and changed stock callers, provider counts, stale edge, late error, slot replacement and E0499 isolated in a four-job grid verified. Explicit capacity and cycle refusal, no inter-block polling. The 1024-entry static owner queue admits this workload only. Contextual solver and interning still ordered.
Four balanced scored pairs after warmup. Warm one/eight paired through-Cargo savings over slots 1.715/9.214 ms and lexer service savings 1.435/4.048 ms. Independent CPU remains faster. Separate traces peak four concurrent lexer launches. 68.12% of summed inference block time in the ordered region for eight. advance_token determines all eight inference tails. GPU projection input is still host-resolved. Original source, stock optimization and five-package goals stay open.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Added and measured parallel inference preparation, adjustment publication and runtime local allocation. GX10 short screen supported a narrower GPU scheduling improvement. No end-to-end CUDA win over the matched CPU.
<!-- SECTION:FINAL_SUMMARY:END -->
