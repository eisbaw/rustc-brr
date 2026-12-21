---
id: TASK-055
title: Compile the frozen tiny executable and bench_input with the resident compiler
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T10:40:00Z'
updated_date: '2026-12-21T17:13:00Z'
labels:
  - wave4
  - whole-crate
  - compiler
  - coverage
dependencies:
  - TASK-052
  - TASK-053
priority: high
ordinal: 56000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/source-programs to compile an ordinary executable crate through native program entry and calls into the standard library. Include the bench_input library and its type and value metadata under the frozen release settings. Use a single indexed GPU submission per selected crate. Preserve host expansion and linkage costs as separate measurements.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Verify the unchanged tiny binary and independent valid, parse-error and panic cases against stock. Account for all native definitions, program entry, reachable specializations and imported symbols. Require device-derived provenance for bench_input::BIAS and its type, with no fabricated native receipt for a constant-only library.
- [x] #2 Reject missed submissions or a substituted CPU body. Keep resolved and raw-source entry points distinct. Record GX10 source ownership, measured critical path, generated quality and ceiling including CPU work in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Port source constants to declaration metadata. Extend indexed MIR GPU backend to native program entry and allocator, calls and cleanup tables. Compare stock and GPU in frozen Cargo, instrument and trace both selected units and reject missing ownership.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
055 entry path at 616db92ce. Keep the full stock CrateInfo/linker for startup files, std and panic runtime, replacing only codegen. rustc_monomorphize/src/collector.rs:1804 already collects main and lang_start::<Ret>. Mirror rustc_codegen_ssa/src/base.rs:520–611 with a GPU-emitted AArch64 main shim (x2←argv, x1←sxtw argc, x0←Rust main address, w3←entry.sigpipe, call resolved Start, return w0). Never jump to Rust main directly. Include Start’s generated closure/vtable and reachable shims, std::rt::lang_start_internal remains a normal import. Critical: gpu_only currently sets allocator_module=None in interface/passes.rs:1386. Generate the allocator aliases as GPU tail branches using base.rs:662,692 allocator_kind_for_codegen + allocator_shim_contents, exact mangled names and no-alloc-shim marker from rustc_codegen_llvm/src/allocator.rs:53–102. Select explicit binary mode, not gpu.rs:620’s rlib path.
Unwind: replace wide.rs:707,729 cleanup traps/rejections with explicit indexed cleanup, continue, terminate, unreachable and resume. Preserve live cleanup CFG through optimization. Device-select out-of-line landing pads which spill x0/x1 once before entering cleanup, reload x0 for _Unwind_Resume, route double panic to Rust’s PanicInCleanup lang item. Mirror SSA mir/block.rs:239,429,2233. Extend typed-mir/unwind.hpp + whole-backend/object.hpp with .gcc_except_table and zPLR CIE, PREL32 FDE→LSDA and indirect pcrel personality pointer via relocated read-only slot. LSDA offsets are function-relative, sorted, action=0 for cleanup. Include ordinary propagating BL/BLR calls with landing-pad=0. Gaps imply termination, std/src/sys/personality/dwarf/eh.rs:119–132. gcc.rs:361 uses IP−1, cover actual call instruction. Test nested Drop order/exactly once, catch_unwind outside selected frame, double-panic subprocess, argv and exit.

Fork 37402e7ca, candidates/source-programs and just source-programs. GX10 final frozen release exit 0 runs/source-programs-0ohfl8m_. One SRC5 request for public constant type/value and one GPU7 program request covering 53 mono bodies plus 6 generated definitions. All 59 text definitions and 21 imports audited, 59 FDEs, 93 calls, 35 pads. Verified executable entry traps, cleanup and catch, double panic, exact external type before and after public edit, no-op zero submissions, opposite type E0308 and invalid overflow Cargo 101. Missing dispatch, CPU substitution and wrong-output mutation caught. Pre-review direct reproduction of missing checked multiplication input at mask 31 led to fixing SSA reads and defs, with dynamic regression on both masks. CUDA memcheck, synccheck and racecheck passed on constant, executable and catch fixture. GX10 check_lexer.py, check_library.py and check_unicode.py exit 0. QA just e2e and test passed. Hyp H-2b0223bd E-0adb7826 D-587b2d13 D-6798abfd. Warm GPU 179.48 vs stock 193.16 and shared CPU 181.10 ms. Paired stock/GPU 1.126× [1.019,1.144], CPU/GPU 1.027× [0.948,1.083], cold 0.450×. Worker-only ceiling 1.049×, including pack 1.100× relative to profiled candidate. No 2× or isolated hardware speedup. Host frontend, MIR and linking remain. Child tasks own the additional crates.
<!-- SECTION:NOTES:END -->
