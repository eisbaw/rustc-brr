---
id: TASK-016
title: >-
  Profile the rustc and transport costs outside GPU execution on the 4096-export
  workload
status: Done
assignee:
  - '@codex'
created_date: '2026-12-20T19:38:00Z'
updated_date: '2026-12-20T19:48:00Z'
labels:
  - research
  - profiling
dependencies:
  - TASK-014
priority: medium
ordinal: 16000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
GX10 scale-a6c6eyw4 at 4096 exports measured 366.247 ms median outside pack-through-publication vs 10.872 ms packing, 7.849 ms after packing including 1.757 ms service. Both flat CPU and warm GPU beat LLVM equally on linked O0 builds. Identify where the time outside worker execution goes before considering earlier offload.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Attribute the outside interval to startup, analysis including MIR production, teardown and residual using separate traces of pristine LLVM and matched flat CPU and GPU.
- [x] #2 Decompose packing, IPC, queueing, transfer and publication for each backend. Test a targeted change against the same balanced independent-export sweep with native checks and report the end-to-end effect and remaining uncertainty in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Collect separate GX10 4096-export phase and transport traces for pristine LLVM, flat CPU, cold CUDA and persistent CUDA. Choose one intervention from the observed cost, repeat the balanced native sweep with matched settings and compare in Hyp.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Eight-job GX10 sweep scale-t1wgdk65 passed 420 native checks plus four mutation controls, warm linked median 268.935 ms against 277.091 CPU8 and 377.674 LLVM at 4096. Nonce-linked service and syscalls plus Nsight replay identified a cold process exit gap, tracked in TASK-017. Additional default-job comparison because just scale rebuilds nvcc outputs with differing binary hashes despite unchanged sources.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
H-7c3fa069 supported in E-5d747e0d, with D-f78023f2 retaining diagnostics and timing inputs. Type and MIR checks dominated. Eight frontend jobs cut linked latency by 27–35% for LLVM, CPU8 and persistent GPU on the 4096 synthetic O0 fixture. Warm vs CPU8 remains unresolved. Full query profiling creates severe overhead and cannot establish speed. Verified with two balanced sweeps (840 native checks and eight detected mutations), same-worker default control scale-xqi55oxn, separate crox, strace and Nsight probes. QA just e2e exit 0 with three smoke checks and architecture GO. Follow-up TASK-017.
<!-- SECTION:FINAL_SUMMARY:END -->
