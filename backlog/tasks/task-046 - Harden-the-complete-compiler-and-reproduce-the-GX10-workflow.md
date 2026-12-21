---
id: TASK-046
title: Harden the complete compiler and reproduce the GX10 workflow
status: To Do
assignee: []
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T08:21:00Z'
labels:
  - wave3
  - whole-crate
  - hardening
  - verification
dependencies:
  - TASK-044
  - TASK-045
priority: high
ordinal: 46000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Audit the stabilized compiler and measurement paths. Include deferred review findings, corrupted inputs, stale receipts, register pressure, lifetimes, ABI, compilation errors, cancellation and reproducibility. No persistent format or public ABI freeze is intended in this experimental wave. Recheck target identity beyond llvm_target for non-GNU systems, regressions in the explicit LLVM pipeline guards and missing downstream LTO bitcode. Require a clear unsupported outcome wherever the selected path cannot honor the options.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Use seeded differential Rust programs, deliberate corruption, CUDA memory, synchronization and race checks plus the native regression gates. Reproduce and correct confirmed defects and preserve failing cases.
- [ ] #2 Restore a clean compiler checkout from the bundle, verify published recipes and claims against artifacts and remeasure any affected confirmation. Record exact coverage and remaining limits in Hyp.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
From TASK-038 review. Test very long (bounded) chains with tail live values for fixed-point liveness performance and classify timeouts. Track 512-byte scratch per input instruction and retained stack frame size. GPU_STACK_ONLY replay control uses fresh targets, assert activation in any Cargo measurement. x8 must not conflict with future indirect-result ABI. Check actual x19 through x28 saves AND restores independently and caller canary survival through generated functions. Highest save pair is currently a proxy. SP-relative access count excludes typed loads via x15.

From TASK-039 QA. Verify catch_unwind through a >4 KiB frame with callee saves and Drop, not merely separate tests for stack probes and unwinding. Confirm malformed bounds Assert with both extra tags zero cannot select a different panic call ABI. Tie each panic import to its type, mutate actual call shape. Confirm explicit cleanup refusal or proper support. Stale non-unwind comment in driver whole.rs.

From TASK-044 nested review. Validate HIR declared signatures before tcx.symbol_name to avoid triggering host type recovery on unsupported placeholder returns. Confirm pending host diagnostic errors/delayed bugs cannot install a resident object after a failing build.

TASK-044 HIR parent review. Add direct overlapping sibling &mut arguments (device code 5) and a separate valid two-phase reborrow like take(p,*p) currently rejected by a conservative reservation mask. Keep kernel check_lower_ms nested in times_ms interval 2, not added to it.

TASK-040 parent review. Explicitly reject duplicate GPU6 (family,substs) keys and mutate one. Validate standalone and batch specialization with malformed facts. Include actual monomorphization_collector_graph_walk and partition_and_assert_distinct_symbols in captured driver host filter. Signed tag widening requires explicit rejection or correct sign extension.
<!-- SECTION:NOTES:END -->
