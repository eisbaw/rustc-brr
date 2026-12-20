---
id: TASK-013
title: Support native Cargo dependency outputs and invalidation on the GPU path
status: Done
assignee:
  - '@cargo'
created_date: '2026-12-20T19:10:00Z'
updated_date: '2026-12-20T20:10:00Z'
labels:
  - resident-mir
  - cargo
  - coverage
dependencies:
  - TASK-007
priority: high
ordinal: 13000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
TASK-007 probed all 32 Cargo compile units. Cargo requests normal linked and metadata outputs and the bounded single-export object path rejected every unit. The hybrid CLI uses a separate GPU kernel crate and CPU Cargo build script. Enable native Cargo use from rustc and expand from supported free functions. Track remaining language, symbol and dependency blockers separately.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 An ordinary Cargo build consumes a GPU-generated dependency with correct metadata and symbol identity. Test dependent invalidation on a public edit and deterministic unsupported diagnostics.
- [x] #2 Expand the fixed suite probe to identify the first successful GPU unit and report all CPU-only work. Keep the unmodified corpus, byte capture, and negative controls.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Reproduce failed Cargo selection, implement an explicit GPU dependency and a mixed scalar Rust leaf through rustc metadata and linking, verify archive bytes, differential outputs and edited rebuilds on GX10. Record the frozen unit inventory and unsupported cases.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
GPU2 at 14ce6683c introduces multiple exported roots ordered before helpers, symbol names fixed to 31 ASCII bytes and the unmangled fn(u64,u64)->u64 C signature. Native Cargo needs bounded variable-length mangled symbols from rustc and ABI generalization. Keep ELF helper-local symbol ordering and offset scans intact. Test one edited export with its neighbors unchanged.

Forward-carried from TASK-016. E-5d747e0d shows --jobs-frontend=8 with -Zunstable-options reduced linked latency on 4096 O0 exports by 27–35% across LLVM, CPU8 and warm GPU. Match frontend jobs for every compiler, budget for Cargo concurrency, preserve metadata costs and baseline defaults. Reuse identical worker binaries across comparisons. Full self-profiling distorts parallel timings severely. Keep those runs out of latency samples.

GX10 prior object-only Cargo failed with exit 101. Added whole-rlib and explicit mixed leaf requests in fork a7df9521d. GPU4 has nine-word definitions and bounded variable symbols. Only selected rlib units use worker objects. rustc records selector and worker before dep-info. Non-rlib targets keep normal codegen. During development a misplaced request binding and MIR operand borrow failed bootstrap, the CUDA host validator called a device function, and eager diagnostic formatting tripped trimmed_def_paths. Corrected each and rebuilt. An attempted registry switch during standard library rebuild failed for missing core. Both registry switches passed after bootstrap. Future runs should keep target directories isolated across compiler and service changes. Branch protection and linker-plugin LTO now rejected before dispatch. See E-f56e80e2 and D-9dc3db22.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The ordinary path dependency built a GPU-only rlib, rebuilt both crates on implementation and public alias edits, stayed fresh on no-op, matched clean builds, and rejected unsupported operations. All five frozen cases passed. Of 32 Cargo artifacts one had a GPU function, with three CPU relocations and 1,112,064 Unicode scalar checks. Others were CPU-only. No speed claim. Both precommit reviews GO and QA just e2e exit 0 for each code tree, parent just test 9/9. GX10 dev bootstrap, just worker batch flat, just oracle with worker, just coverage, just cargo-gpu, just candidate and manifest verification exited 0. Bundle restore and hyp check passed. No broad sanitizer run.
<!-- SECTION:FINAL_SUMMARY:END -->
