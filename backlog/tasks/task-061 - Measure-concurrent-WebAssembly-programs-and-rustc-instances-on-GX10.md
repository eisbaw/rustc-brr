---
id: TASK-061
title: Measure concurrent WebAssembly programs and rustc instances on GX10
status: In Progress
assignee:
  - '@codex'
created_date: '2026-12-21T19:14:00Z'
updated_date: '2026-12-21T23:03:00Z'
labels:
  - research
  - gpu
  - whole-compiler
  - concurrency
dependencies:
  - TASK-060
priority: high
ordinal: 64000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
User asks how many WebAssembly programs the hardware can interpret concurrently. Build candidates/resident-concurrency. Go beyond the four-slot cap for the real rustc guest. Cover distinct validated programs as well as many instances of the compiler, with per-program files, heaps and outputs. No per-function routing. Report a verified lower bound and resource estimates, not an unsupported absolute maximum.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 On GX10 run a bounded sweep of identical-size real compilations at 1, 2, 4, 8, 16, 32, 48, 64 or larger when memory permits. Check outputs against independent references and include a failed neighbor and serial baseline. Record wall time, kernel throughput, common and peak simultaneous intervals and observed SMs. Verify that every simultaneous job is making progress, not queued.
- [ ] #2 Test simultaneous different Wasm binaries and independent rustc inputs, with no mutable state leakage. Record module/launch/memory identities, physical memory, SMs and actual CUDA occupancy API limits. State what is measured, predicted and constrained by current GX10 load. Do not disturb unrelated GPU jobs or exhaust memory.
- [ ] #3 Keep one-command Nix/Just reproduction and raw evidence in Hyp. Reject a fabricated overlap or swapped result. Do not extrapolate aggregate compiler throughput into single-build acceleration.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Use a bounded independent instance per guest with read-only code/sysroot sharing. Compare metadata to the CPU, validate distinct tiny programs, sample in-kernel progress, reject swapped outputs and false overlap, sweep within a RAM budget, report occupancy and timings in Hyp.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
PAUSED by user. No further work on interpreter except JIT. Original trial-j9pxfq7f exited 0 with up to 128 simultaneous rustc metadata checks and 61,440 distinct additive loop modules. Hyp H-6d709e44 retains exact checker and samples. Checker edits after original launch (alternating add/sub instead of unique add immediates only, preflight and sanitizer hooks) untested. Skipped native regressions, sanitizer runs and full recipe reproduction after stop. Do not mark Done or treat as a Cargo result.

The user explicitly reconfirmed the pause for the entire-backlog goal. Leave this task paused and focus on native compilation. No interpreter rerun.
<!-- SECTION:NOTES:END -->
