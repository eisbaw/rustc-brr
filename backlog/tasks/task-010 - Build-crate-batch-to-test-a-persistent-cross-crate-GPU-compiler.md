---
id: TASK-010
title: Build crate-batch to test a persistent cross-crate GPU compiler
status: Done
assignee:
  - '@codex'
created_date: '2026-12-20T18:20:00Z'
updated_date: '2026-12-20T19:17:00Z'
labels:
  - alternate
  - crate-batch
dependencies:
  - TASK-004
references:
  - PRD.md
priority: medium
ordinal: 10000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Test Hyp X-6a8672c6 in candidates/crate-batch. Allow independent rustc processes to share a persistent GPU worker. Measure batching versus waiting on the dependency graph.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Define process isolation, cancellation, per-request identity and failure recovery. Verify outputs cannot cross crate or revision boundaries.
- [x] #2 Run matched single and multi-crate cases, trace arrival and completion times and measure throughput, tail latency, memory and cold startup.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Share the pilot kernels across an isolated Unix socket service. Benchmark matched single and dependent bursts on the release fork with and without queueing. Stress cancellation, revisions and connection failures. Record evidence and limits in Hyp.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
The persisted service passed both pilot programs through the dev fork (136 ABI inputs, 4 call edges, 4 rejections). Measuring the matched release rustc object path in single, parallel and gated waves. The service uses shared kernels including the same per-instance dataflow and ELF layout. The CUDA slot index is blockIdx.y.

Initial runs/batch-js4ycrha passed, but the single-case statistics overwrote startup metadata for the single-slot service. Fixed keys. Review added digest check before timings. Changed build.sh while retaining old binaries triggered the intended failure (exit 1, runs/batch-wdha9o_0). The final run uses a clean rebuild. Service queue is accept-to-dispatch, including request receipt. Commands and timing boundaries are in candidates/crate-batch/README.md.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Persistent service, independent socket clients and shared y-dimensional CUDA kernels. Final just batch-test on GX10 exited 0 at runs/batch-onhi467f, 390 object recompilations including warmups matched distinct references, 136 native cases plus cancellation, stale protocol, restart and four rejection checks. 12 timed trials per mode per case. Single crate median 336.95ms cold fresh vs 26.78ms warm immediate. Waiting 500us for batches did not help the gated pilot. See Hyp E-8a6117ed and R-21eb7b7b for latency, throughput, memory, checksums and limits. Derive-json prediction remains open pending TASK-013. Architecture GO, QA reported just e2e exit 0. No production speedup claimed.
<!-- SECTION:FINAL_SUMMARY:END -->
