---
id: TASK-053
title: Generate faster native code across complete library call graphs on device
status: To Do
assignee: []
created_date: '2026-12-21T10:40:00Z'
updated_date: '2026-12-21T15:16:00Z'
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
- [ ] #1 Compare matched off/on and stock on stateful, Unicode, Adler, lexer and wide model workloads. Require real transformations and report paired launch-free runtime, text and stack sizes, spills, compile time, memory and quality intervals even if the 1.05 target fails.
- [ ] #2 Prove a wrong transformation fails differential execution. Preserve panic paths and unwinding, aliasing and caller-visible memory, and verify no extra host crossings. Record profiling evidence and unexplained regressions in Hyp.
- [ ] #3 Show how source, typed and wide MIR reach the shared optimizer and its on-device writer. Report each transformation group separately with on/off runs and the same accepted input and output contracts.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Architecture review. Place a bounded indexed optimizer at whole-backend/worker.cu:165 after HIR/raw and GPU6 have become Typed, before both selectors. Use Typed and Wide adapters for one CFG with explicit defs, widths, base+offset places, call/aggregate parts, effects, and every Switch/Check/Invoke/unwind edge. Keep parallel immutable input + deterministic disjoint output arenas, checked growth budgets, no extra host crossings. Share plain C++ host/device pass rules, tie breaks, inline policy, budgets and effect tables with TASK-054. Wrap only execution/scan/barriers in CUDA. Compare exports and per-pass IR hashes with the CPU control to catch skipped work. Keep new interprocedural passes as explicit epochs with identical round budgets.
Prioritize bounded internal nonrecursive inlining with conservative SCC effects, SSA and nonescaping disjoint-field SROA, dead defs, induction simplification and safe LICM. Never speculate traps or move loads across aliasing stores/calls. E-19487ca8 Adler compute has 3,674 instructions, 878 loads+stores, 5,632B frame and no vectors. A real widening byte reduction with proven bounds, wrapping semantics and scalar tail will likely be needed eventually. Both whole-memory/select.hpp:311 and whole-lexer/compile.hpp:557 reserve space for every local. Use segmented live ranges across loop edges and calls, direct register operands, compact spill slots and pinned addressable storage. Keep wide outgoing scratch and indirect x8. Schedule virtual ops before allocation with NZCV/memory dependencies, then recompute offsets, probes and CFI. Avoid reordering emitted fragments.
Add a validated pass mask to whole-batch/ipc.hpp, shared by client and worker direct mode and tracked by rustc dep-info/service receipts. Existing NoOpt leaves allocation active. Run all-off, all-on and one-group-disabled with identical source and exports, actual changed-op/spill counters and paired launch-free quality.py results, code/frame size, compile and memory costs plus deliberate wrong-result mutation. Report quality failures separately from Cargo speed.
<!-- SECTION:NOTES:END -->
