---
id: TASK-046
title: Harden the complete compiler and reproduce the GX10 workflow
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T10:37:00Z'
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
- [x] #1 Use seeded differential Rust programs, deliberate corruption, CUDA memory, synchronization and race checks plus the native regression gates. Reproduce and correct confirmed defects and preserve failing cases.
- [x] #2 Restore a clean compiler checkout from the bundle, verify published recipes and claims against artifacts and remeasure any affected confirmation. Record exact coverage and remaining limits in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Reproduce unsupported target/options, registry invalidation and corrupt requests. Repair encoder, bounds, ABI and tooling. Exercise native releases across CUDA, sanitizer and fresh restoration gates. Reconfirm cold and warm paired Cargo on GX10.
<!-- SECTION:PLAN:END -->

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

QA audit at 2ae9d19 / 03dffe536, confirm. GPU rlibs return bytecode=None and no .llvmbc while rustc_session/options.rs:2365 defaults embed_bitcode=true and codegen_ssa/back/write.rs:406 requires it. Reject effective cg.embed_bitcode for selected GPU rlibs including default with explicit -Cembed-bitcode=no diagnostic. Add no to direct positive recipes in whole-backend/check.py + harden.py, whole-memory, whole-regalloc, typed-mir, whole-hir, whole-lexer/check_lexer.py:117 negatives, direct examples (incl resident-opt). Cover default, explicit yes, thin/fat LTO, linker-plugin-lto, and downstream fat-LTO consumer negative. Distinguish ordinary Cargo implicit ThinLocal from explicit -Zthinlto=yes. Keep SRC1 exact invocation unchanged. gpu.rs:612 checks llvm_target only; aarch64-wrs-vxworks and aarch64-vega-linux-gnu share it. Compare opts.target_triple to rustc_target::spec::TargetTuple::from_tuple("aarch64-unknown-linux-gnu") rather than .tuple() (same-stem JSON spoof). For VxWorks pre-session selected-rlib check or pure unit test since missing target core isn't valid negative.
whole.rs:521 checks only cg.passes/llvm_args/llvm_plugins. Extend reject_options in whole-backend/harden.py with -Cno-prepopulate-passes, -Zinline-llvm=no, -Zllvm-module-flag=qa:u32:1:error, -Zverify-llvm-ir, -Zllvm-target-feature=+strict-align, -Zthinlto=yes plus existing -Cpasses=instcombine and -Cllvm-args=-inline-threshold=1. Assert GPU-specific diagnostic and zero requests/outputs. Gate inside whole::validate_options so LLVM oracle runs remain working. gpu.rs tracks backend file but client.cpp and worker.cu also read GPU_STACK_ONLY, GPU_TYPED_NO_OPT and GPU_SERIAL_PLAN, none tracked. Record via tcx.env_var_os before write_dep_info. Same-target Cargo toggle stack and compare changed member then restore. Replace worker at same path with failing stub. Clean targets behind resident client. README intro and Justfile whole-check 'all modes' predate GPU4/6/7, HIR, SRC1, service. Legacy just confirmation pins 4b0cdece6, label historical. Retain TASK-045 data for exact measured revision, re-run affected pairs when changing facts on actual active paths or timing logic.

Arch read-only audit 2ae9d19. Check whole-memory/image.hpp:60–85 only constant displacement tag 8 even dynamic. In GPU4 pub fn f(i:usize)->u64{7}, mutate return Copy destination from [8,0,0,0,8] to [8,0,0,2,0x80008] (pinned return slot indexed by i, can clobber saved LR). Never execute corrupt native object. Reject malformed indexed scalar statically, require bounds evidence for dynamic local places. GPU4 pub fn f(x:u8)->u8{x/3} mutate Div literal [1,3,0,0,1] to [1,259,0,0,1]. No-opt Selector::read masks to 3 while typed-mir/optimize.hpp may compute reciprocal of 259, x=12 produces 4 vs 0. Require canonical width-bound literals and reject mismatched arithmetic widths. Confirm before fixing.

TASK-045 review. selected_model.ceiling require each selected LLVM emit interval to intersect matched Cargo unit within rounding tolerance, shifted-clock negative. stats.fold uses legacy stream field, service data in cold.jsonl and persistent.json. Report service RSS, pinned/device bytes separately and runtime as 11 checked process launches incl Python output validation.

Fork 0cf06ba3e added target, codegen option, ABI, reply and source-file guards. The adler2 U32X4([u32;4]) failure at runs/typed-mir-two9jqs7 led to 616db92ce representing single-field array wrappers. Restored a clean checkout with only shallow base 520023de9bc5a90231e54237a7d453f9ed5f9a13, bundle and gitlink through nix-shell just setup. Exact SHA, empty git status and git fsck --connectivity-only passed. Dev bootstrap, separate candidate and workers built on GX10. E-9cffbd16 and E-e1cb05af preserve negative reproductions and exploratory failures. X-8c07cefe covers correctness, X-ded88758 the repeat confirmation. Two direct GPU7 switch and prologue trap reproductions superseded a switch-only estimate with a device-wide bounded writer, exact per-fragment counts and an error flag in the existing mapped publication header.

Final GX10 Nix recipes exited 0 on worker, batch, flat, whole-lexer, whole-instances, whole-cargo, whole-check, whole-audit, whole-batch, resident-opt, whole-backend, whole-memory, typed-mir, whole-source, whole-regalloc, whole-hir, coverage, cargo-gpu, differential and separate oracle --worker. E-71e4e698 and E-07e58f87, D-4cf38186 and D-5b67aced retain native, cancellation, corruption, memory, race and sync checks. The first just whole-confirmation exited 1 in the profile guard before timing. E-45475085 and D-4b81a8de preserve the failed sample. Matching Cargo UTC Build start repaired the epoch while retaining the 10 ms intersection tolerance. Both profiles pass and both fail with an artificial 2 s offset. Fresh whole-confirmation exited 0 with all 506 rows and no skipped packages. E-f623f2c0 retains all paired results. Local Nix e2e and test passed, 35 tests. TASK-047 has measurement and hardening follow-ups.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Repaired target, options, freshness, ELF boundaries, source and HIR checks, device image facts, GPU6 duplicates, GPU7 overlap and fragment overflow. Restored and verified 616db92ce from the shallow base and bundle. All final compiler correctness gates passed on GX10. The five-package cold speedup was 0.934× and persistent 1.044×. The 2× and native quality targets remain unmet. H-a243b7c4 supports the targeted correctness subset and H-91aed2fe falsifies the speed and quality claim.
<!-- SECTION:FINAL_SUMMARY:END -->
