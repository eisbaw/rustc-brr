---
id: TASK-060
title: >-
  Build Cargo libraries and executables through the actual device-resident rustc
  driver
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T18:21:00Z'
updated_date: '2026-12-21T19:13:00Z'
labels:
  - research
  - gpu
  - whole-compiler
  - full-port
  - cargo
dependencies:
  - TASK-059
priority: high
ordinal: 63000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The user requests all rustc compilation on GPU. Move from direct TASK-059 experiments into Cargo in candidates/resident-cargo. Run real compiler sessions for every compiled unit on the device. Host only orchestrates, serves source-free probes, stages files, archives completed outputs and links with the system tools. No CPU compiler sessions on source files, premade semantic inputs or synthetic compiler subsets. Record exclusions honestly; no performance claim from a diagnostic.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Build unchanged frozen tiny including bench_input, plus a Rust library with executable bodies and an ordinary dependent binary, through Cargo on GX10. Use the actual whole driver artifact with the full query engine on GPU, GPU7 on-device native emission, normal dep-info, genuine .rmeta and .rlib and native linking. Verify independent stock imports, constant provenance, execution and a native substitution or trap.
- [x] #2 Verify clean, metadata-only, no-op, library private and public edits, invalid and repaired clients. Reconcile physical GPU receipts, request identity, Cargo fingerprints, guest/compiler/worker changes, process traces, no leaked compiler IR and error behavior. Reject unsupported modes and CPU substitutes.
- [x] #3 Profile the end-to-end route on GX10 separately from the mixed-boundary contender. Disclose all host work, input coverage, compiler identity and output quality, measure wall time and report full compiler gaps and concrete next bottlenecks in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Run actual WASI rustc through native Cargo linking with an in-device graph and unmodified pinned linker. Verify edits, provenance and diagnostics.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Architecture review. Seek rustc's own -Zno-link → .rlink → pristine pinned rustc -Zlink-only boundary. In guest keep Cargo --emit=dep-info,metadata,link or dep-info,link, run passes::finish_and_emit_metadata, write GPU7 stream and give Linker::codegen_and_build_linker(tcx, backend, metadata, Some(CompiledModule {object: Some(real_staged_object_path), ..}), true) the final intended filename. rustc_interface/src/queries.rs:29,151–172 appends that module and serializes .rlink without opening it. passes.rs:1384–1404 skips CPU codegen and builds real dependency CrateInfo. rustc_driver_impl/src/lib.rs:763 dispatches -Zlink-only before source parse. This yields normal rlib wrappers incl .rmeta-link via link.rs:543 and native std order via CrateInfo, no placeholder/link-command replay. For bench_input real empty mono set pass (None,true) through existing const-only guard queries.rs:36. Tie device bridge's no-object status explicitly to this successful case, never infer from a missing object.
Set RUSTC to a strict router (or RUSTC_WRAPPER with a separate fingerprint). Allow only exact source-free -vV, print/sysroot and Cargo --print ... - probes on pinned upstream. Actual builds always stage source bytes, pinned std and actual --extern .rlib/.rmeta, retaining argv crate name, edition, cfg/check-cfg, metadata/disambiguator, extra filename, 16 CGUs, release and Cargo JSON. Use absolute matching VFS paths including sysroot and dependency paths so .rlink points at physical files. Flush genuine .d/.rmeta plus link receipt only after success, then JSON artifact notifications. Ship JSON diagnostics separately from VM counters. Track wrapper, guest and worker digests via dep-info. Check -Zlink-only compatibility early with same CFG_VERSION 520023de9. EncodedMetadata serializes bytes, not temp paths (rmeta/encoder.rs:2660). args-cli + pico-args 0.5.0 is a strong extension after tiny. Enable wide unwind for every executable/rlib link guest, equivalent of cross_crate_inline_threshold=Never on body libraries. Existing source-args/check_args.py has probes and ABI oracle.
.rlink includes actual used_crate_source paths (base.rs:1094). Guest must see pinned sysroot .rlib as well as .rmeta for native dependency formats. Preserve original source path spelling when possible (file!(), diagnostic paths), or record explicit path remapping. Private per-unit temp path for GPU object, avoid -Zlink-only deleting shared paths. Buffer artifact notifications until outputs are installed. Cargo pipelining may consume the library's .rmeta immediately on notification. Match Cargo freshness to physical request IDs and timestamps. Cargo can replay cached stderr. Reject stale outputs, swapped metadata, missing dispatch, GPU loss, unsupported flags and host compiler fallback.

TASK-059 fork d43700d9e proves rustc guest metadata is accepted by stock stage 1, and direct device --extern bench_input metadata suffices for unchanged tiny. The private WASI branch in compiler_entrypoint currently insists on exactly one output, runs finish_and_emit_metadata before GPU7 packing and report_unused_features plus delayed-error checks before writing /program.idx. Preserve those guards when extending for -Zno-link. No subprocess, native proc-macro dylib, or guest thread support. Cargo JSON and multiple outputs will require new VFS publication controls and fresh isolated destinations. Test emitted binaries with a coherent system linker PATH to avoid mixing a Nix glibc rpath with the system loader.

Fork 7fbfed3f1 serializes real link requests and genuine metadata from the WASI driver. Bundle restored from only the base pin in a clean bare repository, 32 commits and connectivity verified. Both GX10 fork checkouts fast-forwarded. Built release candidate, CUDA workers and guest. Caught two regressions during tests. Binary cargo check requires zero-byte lib<stem>.rmeta and Cargo can delete a stale binary before a failing rebuild. Added narrow metadata handling and retired missing outputs of failed units only. Bounded memcheck, racecheck and synccheck reached the intended fuel trap with zero reported errors.

GX10 optional extension passed with the published pico-args 0.5.0 source unchanged. Fresh args-cli release including bench_input, pico_args and args_cli took 391292 ms versus 484.600 ms control. All units ran as complete device guests. No-op launched none. Additional independent stock pico_args import returned 42 and instrumenting either from_env or finish in private executable copies produced SIGTRAP. Data D-ff791877 in H-77b7a43f. No acceleration or universal Rust coverage claimed.

Final GX10 nix-shell just resident-cargo graph passed including repaired negative probe cwd, Cargo check, no-op, private and public edits, expected E0061, repair, generic-only rlib, strace and Nsight checks. Fresh tiny and args-cli suites exited 0, as did prior resident-rustc modes and native checks. Clean graph Nsight wall 38.012 s with serial execute kernels 15.178 s and 18.768 s, about 482 MB uploaded per guest. Single-lane guest, real host packaging and native linking, prebuilt target std, fixed release ABI and no compiler residency between crates. H-77b7a43f records red runs, corrected results and raw evidence. TASK-057 holds follow-ups.
<!-- SECTION:NOTES:END -->
