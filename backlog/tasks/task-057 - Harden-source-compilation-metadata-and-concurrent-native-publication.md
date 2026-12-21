---
id: TASK-057
title: Harden source compilation, metadata and concurrent native publication
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T10:41:00Z'
updated_date: '2026-12-21T20:41:00Z'
labels:
  - wave4
  - whole-crate
  - hardening
  - compiler
dependencies:
  - TASK-056
priority: high
ordinal: 58000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Audit the stabilized compiler and gates with all deferred findings. Preserve experimental status of internal formats. Include nonblocking FIFO handling before reads, literal and let/control-flow overflow parity, two-phase reborrows, long backedge liveness, ABI and caller cleanup, malformed ELF section/symbol/relocation indices and host metadata decoding.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Run seeded differential tests, invalid clients, stale typed interfaces, overlapping copies, capacity boundaries including exact fit, relocation-only exhaustion and six wide arguments next to healthy slots. Check failure, cancellation, cold restart, sanitizer logs and no stale publication. Distinguish rejected input from a fatal CUDA context error.
- [ ] #2 Replay documented commands after restoring a clean bundle. Correct confirmed defects, retain minimized reproducers, rerun affected measurements, and record precise residual limits and testing scope in Hyp.
- [x] #3 User replacement for 1 and 2. Repin and rebuild, smoke-test final native frame and optimizer paths, measure a short matched CPU and GPU comparison, record residual scope.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Reproduce native-only source, ELF and capacity failures. Harden shared driver before native GPU and CPU validators. Extend stale dispatch, compiler mutation, relocation, and service isolation tests. Rebuild clean GX10 release pair, replay native measurements and record all limitations.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-048 review. Add a shifted real worker receipt and verify GPU clock rejection on live outputs. Keep explicit launch brackets when profiling short units. Preserve the disjoint-graph precondition of coverage-model's additive winner calculation or use joint DAG replay when selections overlap.

TASK-050 decoder hardening. Exercise more than 128 keys, no public roots, impossible closure parents or substitution/type combinations, mid-identifier offsets and combined duplicate metadata. Test adversarial no_std source constructs, malformed local declarations and unsupported generic typing, declarations shadowing primitives and Copy, inactive template validation and out-of-scope item references. Prioritize body and ABI guards in all modes.

SRC3 does not check unspecialized body semantics. Reject fn f<T: Copy>(a:T,b:T)->T { a+b } pub fn g(a:u32,b:u32)->u32 { f(a,b) } which specializes successfully although Copy alone does not permit +. Validate unreachable templates as Rust before emitting usable artifacts.

TASK-051 SRC4 followup. Restrict cfg_attr payloads to known disabled forms and test inactive modules, added/removed siblings. Prove trusted template variables definitely assigned on every path before admitting new templates. Check truncated root before module lookup under CUDA initcheck, malformed header names, duplicate methods/tables, bad globals and module-name collisions. Include metadata target mismatch and -Zmetadata-crate-hash=no rejection. Probe 24-item capacity and 96-operation limits. Preserve the active API4 mask separately from conservative sibling dep-info.

TASK-052 precommit review. Extend source-cargo stale interface test with immediately preceding private-only object and same stable crate ID, in addition to original typed reply. Reconcile all per-build physical rows against aggregate service records after shutdown, including last request and no-ops. Keep exact dirty set and nonce checks.

TASK-053 hardening handoff. Require a typed CFG register-pressure test combining call substitution on a loop edge with live values across a second surviving call. Feed escaped aggregate fields plus overlapping projections through scalarization, and assert both preservation of memory effects and refusal to promote unsafe fields. For pass ablations, additionally require at least one normalized .text change per group against all-on, alongside changed-op counters, with identical mode-independent exports. Raw namespaces incorporate the literal mask, so distinguish symbol spelling changes and disassembly from opcode changes. Source and typed entry paths should refuse invalid or incompatible masks before publication.

TASK-054 review. Bind the complete transformation-counter row to its physical nonce for concurrent submissions so an exchange between two active requests fails independently of object identity. The current gate compares sorted counter multisets per clean Cargo run. Also test simultaneous malformed bundle errors on CPU and GPU to determine whether the earliest diagnostic is stable across schedules.

TASK-055 review follow-up. Reject mixed RUSTC_GPU_HIR on executable GPU7 requests even when WHOLE selects a different crate. Audit structural validation for device EH output before native publication. Driver currently checks e_shnum==11 on program receipt, TASK-055 independently validates CIE/FDE, PREL32, LSDA and call padding against instructions and tests unwind through GPU code. Stress bad role indices, stale records, malformed adapters, panic=abort and oversized control-flow limits. Existing executable support is for normal Rust fn() indirect calls and standard unwind only.

GPU7 virtual calls encode a method slot 3..4095. For unsized dynamic Drop explicitly reject any path that escapes the current missing-definition or ABI guards. Nullable vtable slot 0 is a separate protocol (rustc_codegen_ssa/src/mir/block.rs:681–723), outside TASK-055.01.

TASK-055.01 review. Check that the first virtual argument matches the complete receiver descriptor so the data and vtable belong together. Exercise zero-count and zero-sized copies plus other strides for overlap-safe moves and fills. Caller fixture currently checks slot 32, invalid slots 2 and 4096, typed u64 overlapping copies in both directions, nonzero fill and saturation. Selector and driver trust type and ABI facts from rustc.

TASK-055.02 review follow-up. Ownership.linked currently compares nonrelocated instruction bytes and symbol extents. Verify resolved CALL26 destinations and all other relocated words independently, including TLSLE and linker relaxation. Reject an ELF with a patched call destination but intact nonrelocated bytes. Harden wide::validate to reject direct local and constant copy extents beyond the actual allocation, including large copies, before launching any kernel. GPU7 now stores x29/x30 at [sp,#16] while x29 names sp for local addressing. DWARF CFI follows this layout. Make frame-pointer-only walking canonical and verify using an independent walker across calls with stack arguments, changes in saved pair count and cleanup paths.

TASK-059 hardening. Add a mixed graph regression for resident-rustc with one valid tiny and one dependency failing type checking. Demand trap=106, steps=0 and no publication for its blocked consumer while the independent graph links and runs. Keep canonical output alias rejection, per-guest diagnostic attribution, and embedded Wasm bytes matched to the independent Wasmtime reference. Extend bounded early-exhaustion memcheck to the complete interpreter path.

Resource note from GX10. A two-graph run allocates roughly 10 GiB on GB10. Do not start overlapping independent stress processes without checking available unified memory. With two such jobs and an unrelated 89 GiB GPU workload, a third diagnostic process returned cudaErrorMemoryAllocation. The optional extra mixed graph sanitizer process was terminated to relieve pressure and supplies no validation evidence. Only the bounded 50000-step CUDA memcheck and CPU VM ASan/UBSan smoke are established by TASK-059.

TASK-060 hardening. The resident WASI compiler currently mounts only RUSTC_ICE=0. Before expanding beyond the verified graphs, support Cargo compile-time environment variables via a bounded allowlist, test env! and option_env! changes including CARGO_PKG_NAME against direct rustc, and reject inaccessible compile-time inputs instead of silently substituting missing values. Probe include! and file! path remapping, untrusted target directories and intermediate Cargo crashes. Retain the CPU-substitution guard with a valid fresh output parent.

TASK-060 review. Extend the ledger to Cargo’s top-level release executable and test its substitution while the hashed release/deps executable remains intact. Test real launcher identity replacement under an isolated manifest and establish that no stale Cargo product can be reused after a compiler change. The current checks compare fingerprints, run the CPU launcher negative with a fresh output, and audit release/deps.

GX10 just resident-cargo graph rebuilt the CUDA executable to eb857a97 from bb053768 using the same Wasm guest e635ed00. Only the worker digest changed in the compiler identity map. The target key correctly switched from 0ac154f0 to e65cb997. Investigate native launcher binary reproducibility and verify the full stale-object replacement case with a prior target in place.

User ended interpreter work after the concurrency diagnostic. Do not spend resources on interpreter regressions, VM changes, or VM measurements. Supersede interpreter-specific follow-ups from 059 and 060. Apply relevant concerns to the native JIT or other native candidates only. Preserve disclosed limitations of retired paths.

Pre-hardening independent native reviews. Supersede VM requests per user. Reuse source-cargo/measure_source.restore(root) clean bundle, source-cargo/journey.generated() on both services. Save member(archive) at :193 after private edit for stale(), compare with fresh tree. Reconcile all nonce/object/request multisets against server.rows() at shutdown. Reuse whole-batch/faults.exercise poison, restart, cancellation, bad nonce, duplicate specialization, oversize switch and memcheck/racecheck/synccheck. Pair healthy and failing slots and prove same service recovers.
Suggested concrete cases (reconfirm). Linux OpenOptionsExt::custom_flags(libc::O_NONBLOCK | libc::O_NOCTTY) and f.metadata().is_file() before take(262145) at source.rs:59, library.rs:439 and bundle.rs:59. Test FIFO including symlink, timeout, untouched output. whole-lexer/image.hpp:200–221 loses bounds on large copies. Change a real GPU7 copy to matched 129-byte operands against a 128-byte direct local or constant. Also exact fit and +1 offset. native_owner.py:138 ignores relocated words. Flip low bit in linked BL imm26 and decode signed target against S+A. whole-backend/select.hpp:11 BasicFragment Words/Relocs exact fit and independently +1 then real oversized switch + six args. Ablate .text ignoring namespaces, nonce bind concurrent counter rows. Swapped data/vtable, ZST and count=0.
Test SRC3 #![no_std] #[repr(u8)] pub enum E{A=0,B=1} fn take(a:E,b:E)->E{a} pub fn bad(e:E)->E{take(e,e)} (E0382). Apply non-Copy moves except IsVariant inspection. Body::infer with symbolic Param on ALL declarations incl dead generic bodies. Validation-only rows excluded from mono counts. library.rs::exports adversarial SRC3 id(x:u64)->u64{x} flip pre-NUL argument tag symbol+37 and NUL+11 from 3 to 6, rebind digest. Restrict SRC3 args/results, key count and public root. SRC4 flip first hidden STT_OBJECT .data st_value to u64::MAX and rebind. Shared validate_object with r_offset section size, r_info=sym_count negatives. Test #![cfg_attr(all(), cfg(any()))] before SRC4 root (stock removes exports). Template must-def using predecessor mask intersection; goto use jumps over init x 1 then branch x eq 1 hit miss. Re-run affected release and matched flat CPU/GPU gates.

TASK-056 handoff, E-4c22c8d9. Preserve native per-trial receipt, archive and entry checks, edited object reconciliation and duplicate witness mutants in candidates/source-confirmation/release.py. Harden trusted 64-bit local fingerprints, relocation and callee verification, private clone detection, explicit per-nonce counter binding and RSS accounting. All 198 ordinary controls for the three programs matched executable SHA-256 on replay, while archived LLVM member evidence covers only the replay. Distinguish inventory-only flags and ordinary optimized LLVM materialization.

User superseded criteria 1 and 2 with short performance-focused checks. Originals left unchecked. Nested fork 415cc6989, restore, sync, repin and all workers built. QA and architecture review approved, local Nix just e2e and test passed (43). Final GX10 frame walker and pressure probes exited 0. Warm restricted 8192 functions ten paired blocks stock/GPU 16.287, equivalent CPU/GPU 1.107. See H-6d2b20f4, E-21f16b63 and E-1ea2d26b for raw data including intermediate rejections, concurrency, sanitizers and matched compiler builds. Stopped long generated driver at block 7 per user. No final broad replay, no new suite claim. See TASK-058 for limits.
<!-- SECTION:NOTES:END -->
