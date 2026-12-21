---
id: TASK-043.01
title: Compile raw Rust source to native ELF entirely on the GPU in the rustc fork
status: Done
assignee:
  - '@source'
created_date: '2026-12-21T08:26:00Z'
updated_date: '2026-12-21T08:58:00Z'
labels:
  - wave3
  - whole-crate
  - source
  - compiler
dependencies:
  - TASK-044
parent_task_id: TASK-043
priority: high
ordinal: 48000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
User direction during TASK-041. Port rustc stages together using index-based device storage. Build candidates/whole-source as a source entry point for the resident compiler. The GPU gets the unparsed Rust file in one request. It must lex, parse, resolve names and bind locals, build HIR, type and ownership check, lower MIR, optimize, allocate, select, relocate and construct ELF. No CPU semantic inputs, CPU-compiled functions or per-pass transfers. Integrate with the rustc fork and the upcoming shared worker. Measure a genuine GPU-only compilation path without attributing normal Cargo metadata to it.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Feed ordinary Rust source bytes plus invocation settings and target only. Prove through instrumentation and tracing that CPU rustc parsing, expansion, HIR, MIR, analysis and LLVM are not invoked for this opt-in native object mode. CPU may handle invocation, IO and linking. GPU owns symbol names and references. Unsupported constructs must be rejected explicitly. Preserve normal checked Cargo mode.
- [x] #2 Compile the unchanged multi-function inventory library plus hundreds of distinct functions, including calls to later definitions, loops, mutable reference state, branching, precedence and shadowing. Compare to stock on AArch64 via an independent linked client. Include malformed syntax, unresolved names and invalid ownership, and a mutation that fails native behavior. Check the compiler for CUDA memory and synchronization errors.
- [x] #3 Record exact limits, remaining CPU phases, device transfer count, end-to-end cold costs, grid sizes and compilation and runtime quality against rustc in Hyp. For TASK-043 retain this as a mode for simultaneous independent source crates, with concrete overlap evidence. Keep these results separate from the frozen Cargo suite.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Direct rustc driver source dispatch with CPU tripwire. Device signature index and parallel parsing into indexed HIR followed by existing resident typed passes. Verify native results and errors on GX10, profile and record evidence.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
QA review at 9020f9455. Route RUSTC_GPU_SOURCE=1 in rustc_driver_impl/src/lib.rs compiler_entrypoint just after stripping argv[0] at :184 before arg_expand_all/handle_options/session config, unconditionally return or early_fatal. gpu::request :377 is already after parse and resolver. Direct release runs/candidate/rust/build/host/stage1/bin/rustc with one .rs, explicit ASCII --crate-name, --crate-type=lib --edition=2021 -O -Ccodegen-units=1 --emit=obj -o x.o, fixed native Linux AArch64. Strict allowlist incl duplicate/missing flags, reject @files, wrong target, extra emits, tuning, mixed GPU modes, backend=llvm, test/lint/metadata/dep-info. Test-only no-host tripwire immediately after source return before :186, show it kills ordinary disabled fork, require armed on valid + malformed probes. Verify raw input including comments byte-for-byte, single settings header, NO host-derived symbols/counts, one worker spawn and no alternate exec. Test invalid syntax with recorded GPU diagnostic and a dead worker yielding no new object. Reuse whole.rs receipt checks without TyCtxt + atomic rename. Keep Cargo rlib path separate.
Lex/index every top-level fn signature first so calls to later definitions resolve, parse per function to device-only HIR1 and validate limits (32 unique bindings incl shadowed, 384 nodes, depth 96, 3 arguments). Assign fresh lexical IDs after initializer, pop on scope exit, shadowed callee must not resolve globally. Enforce all branches, semicolon/tail distinction, comparison non-associativity, operator precedence, literal overflow, comment/keyword boundaries, alias/move/zero-trip ownership. HIR::compile currently trusts host tree shape, child/arity indices and counts. Add early status checks BEFORE reading any header, and bounds guards for padded launches in typed-mir/optimize.hpp:98, whole-memory/select.hpp:297, whole-backend/object.hpp:124. Use byte-derived bounded arenas and launch to capacity without a host count copy. Emit GPU names e.g. crate-length-prefixed crate + function with private helpers local-first (remap call IDs) or hidden global. No rustc mangling claim. Independent Rust client via extern "Rust" #[link_name] plus -Clink-arg=object and --emit=obj stock control + nm-derived link names or separate stock rlib client. Reuse check_hir.inventory 384 vectors, scale 512, whole-instances/probe.py traps. Verify private helper symbol/relocs, conditional mutation, one upload and mapped completion (nsys), no fallback and matched direct object timings. Kernel count is not occupancy.

QA and architecture approved revised source compiler. GX10 just whole-source passed for the 384 inventory, 256 precedence and scope, and 512 seeded model client cases. Fourteen invalid programs rejected on CPU and GPU. Three traps and three zero-return mutations detected, CPU tripwire killed unselected compiler, stale and dead workers rejected. Fifteen sanitizer replays clean. Initial run stopped at a duplicate scope directory, corrected in test. First serial index took 12.381 ms for the 512 case. Parallel compaction reduced it to 0.293 ms, with identical replay ELF and receipt. Fresh bundle restore and connectivity checks passed. GX10 candidate, worker, batch, flat, whole-check, typed-mir, whole-hir, whole-instances, whole-lexer, coverage, cargo-gpu, differential, oracle --worker passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Fork 0cb3c1e903317b4817dc43085497ee2c18a2f544 opt-in source mode returns before CPU compiler session. Device lexing, parsing, resolution, restricted ownership/type checking, MIR, optimization, allocation and ELF in a single request. E-56554e11 A-73803f3f GX10 runs/whole-source-zdjlfan3. Cold scale 572 ms vs CPU 276 ms. No speedup claim. TASK-043 owns concurrency. TASK-046 owns additional malformed and unsupported cases.
<!-- SECTION:FINAL_SUMMARY:END -->
