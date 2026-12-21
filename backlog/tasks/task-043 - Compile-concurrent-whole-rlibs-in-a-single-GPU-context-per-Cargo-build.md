---
id: TASK-043
title: Compile concurrent whole rlibs in a single GPU context per Cargo build
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T09:28:00Z'
labels:
  - wave3
  - whole-crate
  - parallel
  - crates
dependencies:
  - TASK-042
priority: high
ordinal: 43000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
E-83f57a17 records a 360 ms cold rustc compile and 0.184 ms of kernels in a separate replay. Amortize initialization across complete resident crate pipelines with candidates/whole-batch. Schedule independent units when ready, preserving dependency releases. One request per entire crate with no CPU callbacks or cached native answers.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Run independent actual crates concurrently and serialized, plus a dependent graph. Match native outputs and stable object bytes, preserve request identity with failed neighbors and verify cold restarts. Demonstrate overlap using correlated device timestamps or report its absence.
- [x] #2 Measure natural Cargo overlap, per-grid sizes, batch fill, queue wait, memory and elapsed cost including startup and shutdown against one process per library. Record warm results separately in Hyp.
- [x] #3 The frozen pair is dependency-ordered. Use an additional Cargo graph with independent pinned unicode-ident and adler2 libraries for simultaneous submissions, with comparable panic and optimization settings. Keep it outside suite timing. Compare to deliberately serialized execution and report natural overlap separately.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Refactor one-shot pipeline into stream-owned compiler arenas and authenticated local transport. Compare the frozen graph, actual independent registry pair, wide Cargo HIR graph and direct source stress. Validate against native controls, sanitizer replay, profile correlations and mutation tests.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from user's TASK-038..047 request for many concurrent crates. Reuse candidates/unit-streams/README.md live protocol and candidates/crate-batch/{protocol.hpp,client.cpp,build.sh} concepts but direct complete worker mode. Build bounded preallocated independent nonblocking CUDA streams with one context, avoid legacy default stream sync, use reusable device arenas per active unit, input staging and only one mapped object publish. No metadata or analysis roundtrips. Capture real concurrency via timestamp intersections per nonce using CUPTI Nsight+sqlite separate serial vs concurrent plus natural cargo graph. Account for all submission failures. Compare launch overhead. Use unmodified dependency pair plus separate unicode-ident/adler2 Cargo graph AND wide graph e.g. 16–32 differing Rust libraries compiled via Cargo -j8 (including nontrivial per-crate parallelism), build enough work for real overlap. Enforce same profile and pin/verify actual outputs. Activation failures cannot leak stale artifacts. No claim of SM utilization from wall spans. Prior streams had little natural overlap. No per-function fallback. Cache workspaces not answers. Ensure background worker is explicitly shut down with status and logs verified after flush, include startup and teardown in cold runs.

TASK-039 GPU4 E-e53bd143. Cold per-rlib process times 335–360 ms on small crates versus matched early LLVM 36–61 ms. Preserve GPU4 and GPU_TYPED_NO_OPT toggles per request. Counters at final publication include reductions and add 48 bytes after the mapped result capacity. In a shared process measure launch, queue, startup, copies and compile time separately.

Include actual whole-hir submissions across many crates to test the user priority directly. TASK-044 E-5d318373 scale 512 functions cold GPU 525 ms vs pristine 285 ms, 0.588 ms kernels. HIR graph needs one root consumer with independent execution check of all selected libraries. Reuse 512 seeded models or similar differing outputs. Distinguish timings from frozen suite. Measure actual memory footprint and overlap, 120,741,912 bytes output reservation per 512-function request.

Include raw Rust source→ELF in resident service, major user priority. runs/whole-source-zdjlfan3 cold direct 512-function 131,850 B raw source → 219,352 B ELF with ~442 MB reserved output. GPU kernels 1.762 ms but GPU 572 ms vs CPU 276 ms cold. Look at worker.cu full memset/host mapped allocation/startup; preallocate/reuse arenas per stream, reset only necessary ranges on device, preserve deterministic padding/ELF bytes. Profile source-only bulk compile vs serial worker and rustc native materialized objects (add prepared 10 balanced paired wall timings if feasible), aim to exceed 2× here but distinguish throughput stress from frozen suite. Perform genuine multi-crate concurrent overlap of raw source requests in addition to Cargo graphs, no intermediate count readbacks or CPU codegen.

Reuse candidates/unit-streams/README.md live protocol and candidates/crate-batch/{protocol.hpp,client.cpp,build.sh} concepts but direct complete worker mode. Build bounded preallocated independent nonblocking CUDA streams with one context, avoid legacy default stream sync, use reusable device arenas per active unit, input staging and only one mapped object publish. No metadata or analysis roundtrips. Capture real concurrency via timestamp intersections per nonce using CUPTI Nsight+sqlite separate serial vs concurrent plus natural cargo graph. Account for all submission failures. Compare launch overhead. Use unmodified dependency pair plus separate unicode-ident/adler2 Cargo graph AND wide graph e.g. 16–32 differing Rust libraries compiled via Cargo -j8 (including nontrivial per-crate parallelism), build enough work for real overlap. Enforce same profile and pin/verify actual outputs. Activation failures cannot leak stale artifacts. No claim of SM utilization from wall spans. Prior streams had little natural overlap. No per-function fallback. Cache workspaces not answers. Ensure background worker is explicitly shut down with status and logs verified after flush, include startup and teardown in cold runs.
Architecture review @7773070. Reuse unit-streams/service.cu:80–100,148–162 model per bounded slot (one nonblocking stream, one pinned upload, one mapped reply, reusable events, disjoint bump-allocated device arena). Use one stream argument for EVERY kernel, event, memcpy and memset. Only wait after publish and send before reuse. No two-phase D2H or replay barrier in live traffic. Slot high-water memory allocated once avoids cudaMalloc/Free/HostAlloc and global synchronizations per request. Preserve original bytes when hashing GPU6 (worker.cu:110–111 mutates uploaded magic and size). Replace 442 MB blanket clear for ALL modes. Clear sizeof(Object) only. After plan launch stream-local parallel zero [e_ehsize+e_shnum*e_shentsize, obj->size) from &obj->header on device before write_object. Move Names bytes + cfi::cie currently in object.hpp:115–118 to block 0 after clear. Or explicitly zero gaps in plan::add, inter-data padding, sym[0], str[0] and set rel.r_addend=0 at object.hpp:163,186. Keep required error/counters and SRC header/token clears, check device size before writes and publish, replay alternating large/small/errors with poisoned slot, compare byte-identical ELF+receipts.
SRC1 candidate bound 8192 + 1024*items + 256*nodes (<19 MB vs 442 MB), verify against whole-hir/compile.hpp:40–61,123–332. Only scalar operands <=8 bytes, <=384 nodes +4 locals (<4 KiB frame), no data allocation, one Return/FDE per fn. whole-memory/select.hpp reads <=4 words, writes <=3, branch <=12, call <=16 + relocation, If branch + 2 copies + 2 gotos <=28 words. Budget 64 words/node incl 24-byte CALL26. Fixed prologue+3 bool masks+return incl copy <=70 words/fn plus <=144-byte name, symbol, FDE and PREL32 within 1024. Guard actual device cursor ≤ capacity-8 before write/publish to catch future growth. Optionally factor Selector/lower_memory over fragment type and use BasicFragment<40,1> for SRC1, reducing worker.cu:119 reserve 331 MB→65 MB. Keep larger GPU7/general fragments.

Also consider overlaying disjoint scratch epochs. raw/tokens/entries/contexts end after parse/seal, hir::Frame or instance Keys end before lower, alloc::Block live space (173 MB max SRC1) ends after lower. Use one scratch base max(frontend scratch, live, output). Move output clear AFTER lower on same stream. Keep input including tree/names, counters/status/sizes, pieces and code disjoint until writer/publish. check.py assumes exact kernel list. Can clear actual tail using plan lanes after parallel_layout, thread 0 computes size/header, barrier, CTA clears tail, barrier then thread 0 writes names/CIE. No early per-thread return before barriers.

Reuse candidates/whole-cargo/graph.py settings(), env(), build(), inspect() and archives() for the four-unit graph. check_cargo.activation captures per-crate objects once for byte comparison. See E-55117ba4. Fresh Cargo units replay old stderr including PIDs and request receipts. Verify physical daemon counts independently. Use active nonce/service windows for cold/warm timing. Whole mode tracks RUSTC_GPU_BACKEND path and the direct executable file. Ensure worker changes behind client invalidate bindings or require unique workers/targets.

Implemented whole-batch on fork 03dffe536. GPU worker --serve with per-slot stream and bounded arenas, mapped completed objects, direct compiler reused. Nonce and receipt association, poisoned state, cold restart, wrong peer reply, malformed input, three CUDA sanitizers, deterministic archive/direct objects and native execution probes passed. GX10 runs/whole-batch-61_3rlif E-d5446cfe A-cacc90d3. One natural trace per graph. Frozen 916 ms direct to 563 ms incl service, independent unicode-ident and adler2 868 to 444 ms. No overlap for natural pairs. Simultaneous capture burst 813 µs overlap. 16 libraries × 512 generated functions overlap in one GPU context on four streams. Ten balanced cold HIR Cargo pairs 2.200× stock [2.136,2.265] but 1.009× [0.986,1.031] vs matched LLVM. 1.365× runtime regression. Separate direct source 16.208× [15.820,16.613] warm materialized object throughput without linking. Distinct from five-package suite. HIR trace kernel union 7.384 ms including 1.492 concurrent, source 12.033 ms including 7.334 concurrent. Serialized negatives zero. Initial mixed-header build failed (Frame ambiguity, missing cerrno) fixed. Nsight wraps a child process group, switched shutdown to verified PID descriptors. First timing pilot suffered CPython timeout polling, final direct samples use blocking process waits.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
All criteria verified with native parity, rejection and overlap probes. GX10 just worker batch flat whole-batch and whole-check typed-mir whole-hir whole-instances whole-lexer whole-source whole-cargo all exited 0. QA and architecture GO, local Nix e2e and test green. E-d5446cfe A-cacc90d3. No frozen suite speedup or general quality claim. Follow-up hardening in TASK-046.
<!-- SECTION:FINAL_SUMMARY:END -->
