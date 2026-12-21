---
id: TASK-046
title: Harden the complete compiler and reproduce the GX10 workflow
status: To Do
assignee: []
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T09:22:00Z'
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

TASK-041 nested review. Confirm unsized trait-object upcast rejection. wide.rs:303–307 (_, ty::Dynamic(..)) includes dyn Sub → dyn Super and invokes tcx.vtable_allocation((s,...)), which asserts layout.is_sized at rustc_middle/src/ty/vtable.rs:106. Guard (_, ty::Dynamic(traits, ..)) if layout(tcx,s)?.is_sized() or support upcasting. Test unsupported cleanup including core::hint::black_box(123u32) in Drop, arbitrary destination (*_ptr) = pure_helper() must not be elided. Preserve explicit width/float ABI, Cast RegKind and SwitchInt guards.

TASK-041 parent QA. Reconcile all data relocation offsets, remapped symbols and addends with captured indexed requests beyond counting ABS64 and checking import names. Mutate a valid in-range target or addend to prove the gate. Verify outgoing ABI register pair limits and overwritten aliases.

TASK-041 parent architecture. Pin panic BRK specifically at first_token/advance_token, enforce ABI shape, register count and symbol-map bijection on malformed requests, and test overlapping 16-byte raw-pointer pair assignment (wide compile.hpp:224–231 forward copy could overwrite the second source limb, MIR permits initialized scalar pair overlap at rustc_middle/src/mir/syntax.rs:333–338).

TASK-043.01 nested review. Bound source.rs reads with .take(LIMIT+1) before allocation, reject source/output alias via symlink, strengthen ELF shape checks beyond trusted worker header. Verify driver tripwire and GPU worker trace separately. Include malformed source, lexical/semantic boundaries, bounded buffer stress with no CPU fallback or intermediate D2H count.

TASK-043.01 parent. Test nested constant expressions e.g. (1u64-1)-1, direct and indirect lint parity, precise diagnostic offsets, catalog cap and line-boundary negatives. Retain distinction between standalone worker replay, driver tripwire + byte capture and end-to-end process tree trace. Distinguish padded and active grids.

TASK-042 review. Verify actual same-path worker replacement invalidation separately from backend selection change and stale reply. Validate launch shapes incl all remaining kernels in profile_cargo. Distinguish duplicate detection of three witnessed roots from CPU-owned downstream generic instantiations and Cargo cached stderr.

TASK-043 QA. Add baseline.check_cargo_config(root) to service gate to detect ambient Cargo configurations and synchronize shared service log reads with completed requests (replies sent before server logs fflush can rarely undercount).
<!-- SECTION:NOTES:END -->
