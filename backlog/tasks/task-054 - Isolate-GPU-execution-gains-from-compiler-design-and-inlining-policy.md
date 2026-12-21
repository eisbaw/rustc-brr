---
id: TASK-054
title: Isolate GPU execution gains from compiler design and inlining policy
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T10:40:00Z'
updated_date: '2026-12-21T16:48:00Z'
labels:
  - wave4
  - whole-crate
  - control
  - cpu
dependencies:
  - TASK-052
  - TASK-053
priority: high
ordinal: 55000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Implement candidates/source-flat-cpu as an independent control using the same indexed compiler rules, accepted source input, materialization, optimization policy and native output contract. E-71e4e698 found 2.159× versus stock on generated HIR Cargo but only 1.007× versus matched LLVM.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Compile the same source libraries and edited clients, with equal job budgets. Reconcile exported interfaces, semantics, code size and instruction differences. Detect a skipped pass or a changed inline policy.
- [x] #2 Run balanced CPU, GPU, pristine and matched LLVM trials on GX10 with raw data in Hyp. Separate cold and persistent lifetimes. Withhold device-only attribution wherever equivalence fails.
- [x] #3 Require the TASK-052 and TASK-053 interfaces with identical exported sets for both optimizer modes. Mark configurations lacking a flat CPU comparison as ineligible for GPU-specific attribution.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Compile the shared indexed pass headers with a CPU execution policy. Verify native and service replay equivalence, physical requests, edits and mutations. Compare cold and warm four-way balanced clean GX10 Cargo builds under a common affinity budget, recording all samples and negative outcomes.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Pre-implementation QA. Compile the kernel headers via g++ without CUDA headers/runtime. Model one logical lane per CTA (threadIdx.x=0, blockDim.x=1, thread-local block index), bounded CPU pool across complete functions/items, phase joins matching whole-backend/worker.cu:135–194. Only in that one-lane policy are barriers identity and __syncthreads_or(v)=v. Keep atomics on cross-function status/min, counters and fragment overflow, local scratch per owner. typed-mir/optimize.hpp:97, whole-regalloc/allocate.hpp:121, whole-memory/select.hpp:302, whole-lexer/compile.hpp and object.hpp:134 all stride blockDim.x. Use existing object.hpp:24 serial plan branch and prove parity with GPU_SERIAL_PLAN on/off. Exception whole-source/lex.hpp:211–284 compact uses full warp ballots and fixed Threads=256 even in two catalog loops. Factor a scalar stable prefix implementation and adapt both loops, preserving exact limits and earliest diagnostics. Run lex_lines per byte and parse_bodies/hir::compile per item. Compare shared compiler implementation under two schedules, not independent compiler correctness. Check identical raw request bytes, Stack/NoOpt/SerialPlan per-request flags (whole-batch/ipc.hpp), pass counts, intermediates, final ELF including .strtab ABI rows, diagnostics and rejections. Compare CPU single/parallel with GPU, mutation by skipping one pass or changing policy, and pinned stock client plus independent oracle. Use separate worker identities and verify no CUDA runtime/library/device usage. Bound all slots and CPU threads to the same job budget. Avoid eagerly clearing hundreds of MB of reserved scratch that GPU does not touch. Preserve ipc::Limit and allocate aligned host arenas. Report cold direct, warm resident and real Cargo independently.

TASK-052 handoff. Reuse candidates/source-cargo/{source_graph,journey,measure_source}.py. Service.env now includes required GPU_WHOLE_SERVER and GPU_WHOLE_DIGEST with trusted launcher check_identity() before target reuse. Physical receipts are correlated by request/object within start/end intervals and fresh sets. Build both SRC2 and frozen SRC4+GPU7 policies. Preserve the active optimizer setting in physical() when validated. E-50801f5c and E-1c3d2d02.

TASK-053 handoff. GPU_SSA_MASK is decimal 0..31 with '+' and leading zeroes accepted. Absence preserves previous behavior, zero sets ipc::Probe=256, positive values shift left by ipc::PassShift=3. Check identity and source namespace for each. Pass mask through source_graph.invoke and inspect. Policy collisions with GPU_TYPED_NO_OPT and GPU_STACK_ONLY are invalid. For CPU single-lane emulation, after typed optimization or wide simplification call ssa::summaries over one logical lane per typed item only if bit 1. Follow by ssa::transform (per item, blockDim.x stride) when summarizing or any of mask bits 2,4,16 enabled. Bit 8 affects selection and allocation. Share the actual headers, including __ffsll(a) 1-based bit index and atomicCAS with old value return. Compute spill counts and all pass counters via Image.stats before publication. Compare GPU and CPU at mask 0 and 31 plus historical off, all on and a deliberately skipped group. Existing source namespace intentionally depends on exact mask spelling. Compile the exact same requests for backend parity. On SRC2 models, shifted-add strength reduction (1+2^k) depends on bits 4+8. A wrong shift is detected by device-ssa/measure_ssa.py.

Implemented candidates/source-flat-cpu and just source-flat-cpu. Host-only schedule reuses indexed compiler headers, runs one serial lane per crate in independent slots and never falls back to CUDA. Paired clean Cargo requests, objects, pass counts, linked outputs match on both graphs. Off/on export inventories, exact .text checks, register-pass omission, stock clients, automatic no-op, leaf, public, private, broken and repaired edits passed. Early direct check exit 1 detected missing zero CPU counters for rejected source. Fixed. GX10 final nix-shell just worker batch flat source-flat-cpu exit 0 including nine CUDA sanitizer checks. Local source-flat-worker inventory and six ASan/UBSan replies matched. Coordinator QA reported just e2e and test exit 0, 42 tests, architecture GO. No full historical or five-workload confirmation here. H-7a95b707 evidence E-35ad31e2 and D-3c8b80f8 contain order and raw rows. Compiler flat/GPU 0.4900 cold and 0.9736 persistent, generated 0.7617 and 1.0224 [0.9935,1.0413]. No demonstrated accelerator-only win. New unverified boundaries ineligible. Handoffs TASK-056 and TASK-057.
<!-- SECTION:NOTES:END -->
