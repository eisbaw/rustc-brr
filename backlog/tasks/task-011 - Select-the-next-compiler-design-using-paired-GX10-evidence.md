---
id: TASK-011
title: Select the next compiler design using paired GX10 evidence
status: Done
assignee:
  - '@codex'
created_date: '2026-12-20T18:20:00Z'
updated_date: '2026-12-20T19:27:00Z'
labels:
  - decision
  - gx10
dependencies:
  - TASK-008
  - TASK-009
  - TASK-010
references:
  - PRD.md
priority: high
ordinal: 11000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Compare compatible frozen revisions against the original control and each other. Decide whether to combine, expand, replace or retire each approach.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Show speed, coverage, memory, runtime quality and uncertainty for every workload. Distinguish algorithm gains from device gains.
- [x] #2 Assess the linked hypotheses against their criteria. Explain remaining ceilings and create the next work items in Backlog with concrete tests.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Review the measured GX10 scopes and criteria, assess each in Hyp, select which mechanisms to retain and connect the existing scale, code quality and Cargo tests.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-008. Hyp E-746896aa covers 12 balanced paired O3 linked trials on each supported kernel. Median LLVM/warm through-link speedups 0.94 and 1.04 with both intervals crossing unity. Warm service improves fresh GPU by over 3x, but generated code ran 7.85x and 13.53x slower than LLVM. No native suite result. TASK-015 addresses O3 quality. Distinguish CPU driver/link overhead from object latency.

Wave 1 decision on GX10. Use upstream 520023de9 as the release baseline. Combine the resident-mir path of 4ff97d58c with a persistent one-slot worker and immediate dispatch for research. Keep cold trials separate. Retain flat-cpu to isolate device effects and drop the intentional 500 µs queue delay from the default experiment. No suite speedup is established.

Frozen release suite (E-4751c3d1 and E-5825dcb3). CPU output passed in every row. Each range covers 10 builds. RSS is the largest individual process peak observed across trials in KiB. Replay is a fixed-schedule sensitivity estimate with selected phases free. All GPU requests failed before MIR inspection. GPU wall, memory, program quality and confidence intervals are unavailable for every suite row.

| Workload | CPU median ms [range] | CPU RSS | GPU units accepted | Replay |
| --- | ---: | ---: | ---: | ---: |
| tiny | 188 [157–205] | 167184 | 0/2 | 1.18× |
| args-cli | 287 [255–323] | 180792 | 0/3 | 1.44× |
| generic | 1137 [1047–1189] | 299648 | 0/4 | 1.24× |
| compiler (lexer) | 380 [348–418] | 180504 | 0/4 | 1.53× |
| derive-json | 2948 [2855–2974] | 349764 | 0/19 | 1.39× |

Separate supported kernels at O3 (E-746896aa). Medians are LLVM / fresh GPU / warm GPU. RSS is median largest process peak in KiB. Paired 95% resampled intervals use 12 triples. Checksums matched. CPU driver compilation and native linking count in all modes. The persistent service consumed another 102124 KiB host peak and 2765112 bytes in GPU buffers, excluding context costs. Fresh means a new process while the idle service exists.

| Workload | Through link ms | RSS | LLVM/warm build | Warm/LLVM program runtime |
| --- | --- | --- | --- | --- |
| pilot | 130.77 / 441.52 / 137.79 | 148824 / 147782 / 148446 | 0.94 [0.82–1.06] | 7.85 [4.85–8.81] |
| tree | 145.65 / 436.53 / 135.55 | 148858 / 147384 / 148082 | 1.04 [0.92–1.22] | 13.53 [6.48–13.62] |

Mechanism checks. E-cd2d067c proves pilot residency. E-997e050a reports byte-identical flat CPU/GPU objects, with CPU winning compute replay for both inputs. CPU worker memory was not measured in that ablation. The roughly 3.2× improvement in linked time over fresh GPU came from worker reuse. Neither the flat layout nor the device has demonstrated an end-to-end win over LLVM. E-8a6117ed isolates synthetic object-only waves. One, four concurrent and gated 1→3→1 requests took 26.78/27.00, 27.52/28.56 and 81.57/85.03 ms for immediate/delayed submission. Upper 95% reduction limits were +3.79%, −1.73% and +1.97%, with identical object output. The delayed service used 11060448 vs 2765112 GPU buffer bytes. No application runtime comparison was made in that scheduling experiment.

Hyp assessments A-06a8c2be, A-b8df0464, A-05f6072d and A-59e04a6b document criterion scope. The 1.35× replay leaves 6–54% unexplained. Confirm what earlier work or changed dependencies can save before extrapolating. The current fork fails coverage and quality. Keep every rejection in the denominator.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Keep LLVM as default. Continue the GPU experiment with immediate persistent dispatch and a matched flat CPU control. Reuse follow-ups filed from this wave. TASK-014 tests 1/16/256/4096 exports with checked symbols and paired CPU comparisons. TASK-015 must reduce helper calls, register traffic and runtime cost at O3 while retaining the O0 differential checks. TASK-013 must prove native Cargo consumption and invalidation on a public edit. Reassess the 2× and 5% quality thresholds only on the supported frozen corpus. Hyp assessed all four claims and validated 43 objects.
<!-- SECTION:FINAL_SUMMARY:END -->
