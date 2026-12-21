---
id: TASK-053
title: Generate faster native code across complete library call graphs on device
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T10:40:00Z'
updated_date: '2026-12-21T16:31:00Z'
labels:
  - wave4
  - whole-crate
  - compiler
  - quality
dependencies:
  - TASK-048
priority: high
ordinal: 54000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
E-07e58f87 and E-71e4e698 show that fast compilation can produce poor native code. In candidates/device-ssa port a coherent interprocedural optimizer, scalar replacement, loop simplification, register and spill placement and instruction scheduling across indexed IR. Use the existing GPU-only object writer and a device-side optimization-off control.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Compare matched off/on and stock on stateful, Unicode, Adler, lexer and wide model workloads. Require real transformations and report paired launch-free runtime, text and stack sizes, spills, compile time, memory and quality intervals even if the 1.05 target fails.
- [x] #2 Prove a wrong transformation fails differential execution. Preserve panic paths and unwinding, aliasing and caller-visible memory, and verify no extra host crossings. Record profiling evidence and unexplained regressions in Hyp.
- [x] #3 Show how source, typed and wide MIR reach the shared optimizer and its on-device writer. Report each transformation group separately with on/off runs and the same accepted input and output contracts.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Port a bounded whole-crate optimizer and register/spill scheduling to shared device compiler, expose group controls, verify raw and MIR paths against runtime, mutation, unwinding and CUDA checks on GX10.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Architecture review. Place a bounded indexed optimizer at whole-backend/worker.cu:165 after HIR/raw and GPU6 have become Typed, before both selectors. Use Typed and Wide adapters for one CFG with explicit defs, widths, base+offset places, call/aggregate parts, effects, and every Switch/Check/Invoke/unwind edge. Keep parallel immutable input + deterministic disjoint output arenas, checked growth budgets, no extra host crossings. Share plain C++ host/device pass rules, tie breaks, inline policy, budgets and effect tables with TASK-054. Wrap only execution/scan/barriers in CUDA. Compare exports and per-pass IR hashes with the CPU control to catch skipped work. Keep new interprocedural passes as explicit epochs with identical round budgets.
Prioritize bounded internal nonrecursive inlining with conservative SCC effects, SSA and nonescaping disjoint-field SROA, dead defs, induction simplification and safe LICM. Never speculate traps or move loads across aliasing stores/calls. E-19487ca8 Adler compute has 3,674 instructions, 878 loads+stores, 5,632B frame and no vectors. A real widening byte reduction with proven bounds, wrapping semantics and scalar tail will likely be needed eventually. Both whole-memory/select.hpp:311 and whole-lexer/compile.hpp:557 reserve space for every local. Use segmented live ranges across loop edges and calls, direct register operands, compact spill slots and pinned addressable storage. Keep wide outgoing scratch and indirect x8. Schedule virtual ops before allocation with NZCV/memory dependencies, then recompute offsets, probes and CFI. Avoid reordering emitted fragments.
Add a validated pass mask to whole-batch/ipc.hpp, shared by client and worker direct mode and tracked by rustc dep-info/service receipts. Existing NoOpt leaves allocation active. Run all-off, all-on and one-group-disabled with identical source and exports, actual changed-op/spill counters and paired launch-free quality.py results, code/frame size, compile and memory costs plus deliberate wrong-result mutation. Report quality failures separately from Cargo speed.

Nested f7666f6a098da2d0ff1e213dfb7d0f9828a01785 and parent implementation reviewed by QA and architecture. Local nix-shell just e2e three smoke cases exit=0, just test 42 tests exit=0 before and after the measurement correction. Bundle and diff checks exit=0. GX10 dev stage 1 and optimized compiler builds exit=0. Initial worker build exit=2 on duplicate host variable, corrected. First prototype sweep exit=0. An instrumented rerun exited 1 because pristine models have zero archive .text. Now require all 8192 linked definitions in each executable and compare their text, frames and instructions. Final just device-ssa runs/device-ssa-otb2667y exit=0, no skips. All 15 device sanitizer checks clean. H-a84aa4e6, E-ce6c45a8, D-28c22633 and G-2d21cef9 retain evidence and unresolved deficits. On/off launch-free medians state .702, Adler .813, Unicode .666, lexer .764, models .553. On/stock 3.123, 35.878, 5.032, 25.721 and 1.977. All fail quality. Single build costs include process, recording, and diagnostic overhead except Cargo models with a warm resident service. No speedup claim. All five groups proved meaningful via code and counters. Wrong shift, trap, alias, memory, panic and unwind checks green. Follow-ups recorded on TASK-054 and TASK-057.

GX10 nix-shell just device-ssa typed-mir whole-lexer source-rlib source-types source-unicode exited 0 with no skips. Source-types wrong bytes are deliberate mutation counts. Additional SRC3 mask 31 runs/device-ssa-types-tbrs22ym exited 0 for choose and records, checking raw receipts and archive membership, exported inventory, no host body processing via process traces and independent reference bytes from stock consumers. Respectively 11 and 8 definitions, 56 and 32 direct scalar selections. hyp check exit=0.
<!-- SECTION:NOTES:END -->
