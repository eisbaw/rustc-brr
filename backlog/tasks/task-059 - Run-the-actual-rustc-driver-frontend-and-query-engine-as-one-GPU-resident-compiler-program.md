---
id: TASK-059
title: >-
  Run the actual rustc driver, frontend and query engine as one GPU-resident
  compiler program
status: To Do
assignee: []
created_date: '2026-12-21T17:38:00Z'
updated_date: '2026-12-21T18:02:00Z'
labels:
  - research
  - gpu
  - whole-compiler
  - full-port
dependencies:
  - TASK-055.02
priority: high
ordinal: 62000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
User directive during TASK-055.02. Port the complete compiler instead of offloading functions. Build candidates/resident-rustc from the actual pinned fork. Compile the driver and its transitive Rust compiler crates as one executable portable program, load it onto GX10 and run real compiler control flow on the GPU with no CPU compiler queries. Start from full WASI driver plus predecoded indexed bytecode with a CUDA runtime and a bounded device filesystem. Keep device metadata, diagnostics and downstream codegen in scope. This is the execution experiment toward a full port. Carry any remaining unported capability explicitly into the plan.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Build a reproducible whole driver artifact from the pinned fork and audit its host dependencies and imports. Execute the same artifact as an independent CPU control. No hand-translated compiler subsets, compiler query overrides, recorded programs or answer caches.
- [ ] #2 Run actual rustc on GX10 from raw inputs through parsing, macro expansion, name resolution, type and borrow checking, real MIR and metadata. Differentially test unseen valid multi-file generic code, macros, a bad type and bad borrow. Prove device execution, actual diagnostics and poison host semantic fallback. Check emitted metadata with a pinned consumer.
- [ ] #3 Connect the resident compiler to on-device native emission for an executable Rust input, without returning IR or sizing data to the host. Include an independent native execution oracle, elapsed and device evidence, concurrency limits and all CPU work. Record exact missing capabilities including LLVM, proc macros, platform and std support. A GPU runtime prototype or version print alone cannot pass.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Parallel feasibility review. Build one statically linked guest driver from actual rustc_driver_impl::compiler_entrypoint or rustc_interface::run_compiler. Disable llvm feature, check_only alone only changes LLVM build scripts. candidates/resident-mir/rust/compiler/rustc_interface/src/{interface.rs:385–456,passes.rs:56,807,933–971,1142–1250} gives session, parse/expand/resolve, normal query providers, type, borrow, MIR and lint checks. No source selector or query overrides. after_analysis can walk actual mono/optimized MIR and encode via rustc_driver_impl/src/gpu/whole.rs:356 on-device. Replace exchange child process by in-device buffer consumption. Return genuine metadata via passes.rs:910 and final ELF or diagnostics once. Host only stages argv, raw workspace and unmodified sysroot/extern files and installs outputs. Keep actual rustc code paths.
Approach wasm32-wasip1 + device-resident interpreter. GX10 build/host/stage0/bin/{rustc,cargo}, build/host/stage0/lib/rustlib/aarch64-unknown-linux-gnu/bin/rust-lld and gcc-ld/wasm-ld available. Download matching std via https://static.rust-lang.org/dist/2026-11-10/rust-std-beta-wasm32-wasip1.tar.xz (HEAD 200, exact checksum in fork src/stage0). Use RUSTC_BOOTSTRAP=1, bootstrap cfg, bootstrap env and Cargo, keep separate runs caches. rustc_data_structures/src/memmap.rs already uses Vec on wasm. One device context per compilation, private linear memory/allocator/TLS/explicit call stack and indirect table, shared predecoded code. Implement bounded device WASI VFS/syscalls, halt on unknown imports, no callbacks. rustc_interface/src/util.rs:199–265 single-job still spawns, change to inline session globals + registry for each isolated guest. Dummy backend util.rs:432 guesses target features. Use exact built-in AArch64 target plus verified target configuration. rustc_metadata/src/fs.rs:42 temp writes/rename and locator need real VFS beyond FileLoader. Account for panic unwinding, proc-macro dylibs (creader.rs:768), 32-bit 4GiB limit and dependency build scripts. Keep proc-macro graphs explicitly unsupported until guest modules load. Native libLLVM.so still 165 MB on GX10, no GPU port. Reuse GPU7 indexed compiler backend for native. No emulation of host queries, import pure runtime only. Goal independent compilation from raw bytes using real rustc, not any replay. Stock ABI via matching target and pinned sysroot/metadata revision. Measure VM time honestly even if orders of magnitude slower than native. Run CPU reference with identical guest first and use it to test/iterate the VM rapidly. Fail closed if unable to support instructions. Differentials on changed sources, compile errors, full positive + rejection, per-stage counters on device, no builds on CPU in timed path.
<!-- SECTION:NOTES:END -->
