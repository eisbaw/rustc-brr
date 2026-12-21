---
id: TASK-079
title: >-
  Port crate-wide name lookup and parallel Rust constant dependencies into the
  resident source compiler
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T21:57:00Z'
updated_date: '2026-12-21T22:07:00Z'
labels:
  - wave5
  - native
  - source
  - experiment
dependencies: []
priority: high
ordinal: 82000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/source-queries for indexed raw Rust crate compilation. Extend the native GPU compiler with crate-wide value namespace resolution and private dependent unsigned const evaluation. Process independent declarations concurrently, support forward references and cross-function uses. Keep all intermediate data on device until the final ELF and export records. Measure a Cargo library consumer on GX10. Distinguish algorithm and device effects.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Resolve calls and unsigned named constants on device. Reject a cycle and name collision, link an ordinary Rust consumer, and match pristine output and CPU control object bytes.
- [x] #2 Compare clean Cargo release latency for a generated non-frozen graph and identical inputs on stock, flat CPU, and CUDA. Measure startup separately, confirm physical dispatch and record failed or slower results in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-a2fa6b36. Freeze 8 generated Cargo release libraries, 48 channels each with 16 interdependent functions and constants. Require all outputs against Python. Verify rejection with the pre-port worker. Resolve indexed symbols and evaluate typed expressions across roots in a device-resident compilation. Compare CPU, GPU and stock including a cold diagnostic and warm clean pairs.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
E-034982e4 on GX10. Before port both schedules rejected the first const at zero. Now 6144 functions plus 6144 private unsigned constants across eight generated release libraries. 384 results per input checked via independent stock and Python output. CUDA and matched host CPU produced byte-identical ELF artifacts and binaries. Cycle, overflow, collision rejected. Nsight confirms 8.508 ms kernel union, 5.251 ms concurrent. Three warm clean pairs gave 2.342× over stock and 0.998× over CPU. Cold 633 vs 507 ms stock including teardown. Generated executable bigger and slower. No suite claim. QA and architecture GO on experimental scope.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Ported crate value lookup and dependent constant evaluation into native source compilation, retained in a single CUDA region with body analysis and code generation. Measured end-to-end compile latency with CPU attribution.
<!-- SECTION:FINAL_SUMMARY:END -->
