---
id: TASK-043
title: Compile concurrent whole rlibs in a single GPU context per Cargo build
status: To Do
assignee: []
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T08:55:00Z'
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
- [ ] #1 Run independent actual crates concurrently and serialized, plus a dependent graph. Match native outputs and stable object bytes, preserve request identity with failed neighbors and verify cold restarts. Demonstrate overlap using correlated device timestamps or report its absence.
- [ ] #2 Measure natural Cargo overlap, per-grid sizes, batch fill, queue wait, memory and elapsed cost including startup and shutdown against one process per library. Record warm results separately in Hyp.
- [ ] #3 The frozen pair is dependency-ordered. Use an additional Cargo graph with independent pinned unicode-ident and adler2 libraries for simultaneous submissions, with comparable panic and optimization settings. Keep it outside suite timing. Compare to deliberately serialized execution and report natural overlap separately.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from user's TASK-038..047 request for many concurrent crates. Reuse candidates/unit-streams/README.md live protocol and candidates/crate-batch/{protocol.hpp,client.cpp,build.sh} concepts but direct complete worker mode. Build bounded preallocated independent nonblocking CUDA streams with one context, avoid legacy default stream sync, use reusable device arenas per active unit, input staging and only one mapped object publish. No metadata or analysis roundtrips. Capture real concurrency via timestamp intersections per nonce using CUPTI Nsight+sqlite separate serial vs concurrent plus natural cargo graph. Account for all submission failures. Compare launch overhead. Use unmodified dependency pair plus separate unicode-ident/adler2 Cargo graph AND wide graph e.g. 16–32 differing Rust libraries compiled via Cargo -j8 (including nontrivial per-crate parallelism), build enough work for real overlap. Enforce same profile and pin/verify actual outputs. Activation failures cannot leak stale artifacts. No claim of SM utilization from wall spans. Prior streams had little natural overlap. No per-function fallback. Cache workspaces not answers. Ensure background worker is explicitly shut down with status and logs verified after flush, include startup and teardown in cold runs.

TASK-039 GPU4 E-e53bd143. Cold per-rlib process times 335–360 ms on small crates versus matched early LLVM 36–61 ms. Preserve GPU4 and GPU_TYPED_NO_OPT toggles per request. Counters at final publication include reductions and add 48 bytes after the mapped result capacity. In a shared process measure launch, queue, startup, copies and compile time separately.

Include actual whole-hir submissions across many crates to test the user priority directly. TASK-044 E-5d318373 scale 512 functions cold GPU 525 ms vs pristine 285 ms, 0.588 ms kernels. HIR graph needs one root consumer with independent execution check of all selected libraries. Reuse 512 seeded models or similar differing outputs. Distinguish timings from frozen suite. Measure actual memory footprint and overlap, 120,741,912 bytes output reservation per 512-function request.

Include raw Rust source→ELF in resident service, major user priority. runs/whole-source-zdjlfan3 cold direct 512-function 131,850 B raw source → 219,352 B ELF with ~442 MB reserved output. GPU kernels 1.762 ms but GPU 572 ms vs CPU 276 ms cold. Look at worker.cu full memset/host mapped allocation/startup; preallocate/reuse arenas per stream, reset only necessary ranges on device, preserve deterministic padding/ELF bytes. Profile source-only bulk compile vs serial worker and rustc native materialized objects (add prepared 10 balanced paired wall timings if feasible), aim to exceed 2× here but distinguish throughput stress from frozen suite. Perform genuine multi-crate concurrent overlap of raw source requests in addition to Cargo graphs, no intermediate count readbacks or CPU codegen.
<!-- SECTION:NOTES:END -->
