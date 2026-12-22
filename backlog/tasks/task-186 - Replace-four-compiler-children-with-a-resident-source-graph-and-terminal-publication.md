---
id: TASK-186
title: >-
  Replace four compiler children with a resident source graph and terminal
  publication
status: Done
assignee: []
created_date: '2026-12-22T15:57:00Z'
updated_date: '2026-12-22T22:46:00Z'
labels:
  - research
  - wave21
  - native
  - cuda
  - compiler
dependencies:
  - TASK-183
priority: high
ordinal: 189000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-source. Attack the host time before and between worker calls. Compile Unicode, the literal input, lexer and consuming Rust binary from original module bytes in one resident dependency graph. Retain all reachable MIR, library data and relocations through executable emission. Start from known device frontends. Accept the new module frontend if available, keep any projected input as a separate identified control. Verify TASK-185’s recorded outcome before raw admission. A rejected frontend leaves the projected control runnable.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Require a native AArch64 executable and observable changes from edits to each of the four units. Prove the source-only path by trapping host compiler opens, callbacks, precomputed local identities and cached products. Reject incomplete answers before publication. Explicitly classify any missing unit, adapter, metadata or runtime. Preserve original TASK-067, TASK-069 and TASK-115 gates. Prohibit intermediate downloads, per-unit host dispatch, source-derived cross-crate identities and program MIR supplied by the host for any of the four raw units.
- [x] #2 Compare complete latency with matched CPU and pristine rustc at 1 and 8 graphs, including host and worker startup and all ingress and publication. Stop at final publication or Cargo exit and measure execution, validation and teardown separately. Report hardware overlap and memory. Separate direct graph results from real Cargo elapsed time. Retain negative results if blocked.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-185 has private ABI output for 74 owners but remains open for full oracle parity. Use a separate direct source graph, no Cargo metadata admission. Shared-bodies control H-695f8d4c beat the arms and lexical alternatives.

796f7cd7 H-4df38b83 E-84ab5ddc. GX10 just graph-source compiled the four original crates, emitted a 94,848-byte freestanding AArch64 ET_EXEC from one graph per client and matched the CPU image byte for byte. Raw source plus identified library slice.tmpl, private lexer ABI, caller limited to the argument/filter/map/sum/display pipeline with a syscall runtime. No Cargo metadata, stock ABI, allocator or unwind parity. 64 stock output comparisons and QEMU replays including separate observed edits of all four units. Invalid edits suppressed publication independently while valid siblings survived. One process, 576 source opens across rotated requests, one upload and final download per graph, 50 CUDA kernels per request. Warm CPU/GPU 0.954/1.396 ms single, 1.170/3.811 ms eight. Cold to publication 3.684/253.697 and 4.919/275.388 ms. Paired GPU speedups 0.684x and 0.303x. Eight-client peak 7 body kernels. CUDA scratch 64179880 bytes/slot plus 133508 request and 115776 reply, excluding context. Pristine Cargo controls 323.434/510.269 ms measured separately. No equivalence to a Cargo build. QA and architecture GO after blocking wait timing, worker digest and per-client rejection fixes. TASK-067,069,115,185 remain open. Cross-crate metadata and runtime quality remain for TASK-187 and 188.
<!-- SECTION:NOTES:END -->
