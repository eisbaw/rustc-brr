---
id: TASK-058
title: Re-plan GPU compilation from source-to-Cargo evidence
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T10:41:00Z'
updated_date: '2026-12-21T21:04:00Z'
labels:
  - wave4
  - whole-crate
  - replan
  - research
dependencies:
  - TASK-057
priority: high
ordinal: 59000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Planning only. Write no implementation. Re-invoke phase2-backlog-snowball with PRD.md, TESTING.md, Hyp results and this wave’s notes. Select the next compiler boundary and workload from observed critical paths, quality and remaining coverage. Plan only one additional wave while the project remains experimental.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Update TESTING.md and assess the registered hypotheses using linked evidence. Create reviewed dependency-ordered Backlog tasks with explicit test oracles, a user journey and end hardening. End the next wave with another self-describing re-plan task unless scope is firm. Keep execution separate.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Planning only with phase2-backlog-snowball. Assess the remaining predictions from archived data. Refresh PRD, research aim and test grounding for native source compilation, fast candidate screens and the measured cost of rustc queries. Plan one experimental wave and request QA, architecture and tooling critique in parallel. Keep the 2× and runtime confirmation thresholds separate from the small proofs requested for exploration.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
New user steering during TASK-055.02. Full port of all rustc from CPU to GPU, no individual function offloads. Include results of TASK-059, update PRD.md and RESEARCH.md for this product target. Whole compiler parity, actual pinned compiler execution, no host semantic queries, device-parallel scheduling and 2× remain the goals. Plan from concrete remaining gaps.

User direction supersedes earlier plans. No further work on interpretation. The only active Wasm route is a native JIT for whole rustc. Include TASK-062 outcomes and E-5b056ec5 on the direct source test, which showed 16.47× vs pristine materialized rustc and 1.108× vs the same compiler on CPU. Keep the two attribution questions separate.

Native architecture advice for continued planning. Pinned upstream 520023de9 already has parallel visits at compiler/rustc_hir_analysis/src/lib.rs:164–207 and rustc_interface/src/passes.rs:1190–1240. rustc_middle/src/hir/prep.rs:43 fork reorders only. Candidate A whole resolved-HIR→checked MIR. Install indexed query ownership before full_analysis (rustc_driver_impl/src/lib.rs:326 upstream), seed HIR + declaration/impl metadata. WF, const and coherence can force typeck transitively. Port root inference, obligations, THIR, MIR, loans, drops and diagnostics into one persistent native program. Key queues by crate + query + canonical key. Keep inference local to typeck_root including closures (rustc_middle/src/query/calls.rs:48–60, rustc_hir_typeck/src/lib.rs:88–137). Preserve anonymous-const feeds, second coroutine pass before definitions.freeze(), cycles/cache publication (rustc_query_impl/src/execution.rs:279–398). Gate all itertools roots with zero host body/provider calls, stable normalized results, compile-fail spans, complete stage timing including packing, matched CPU and stock.
Candidate B alternate typed HIR→MIR checks→native ELF. Host typeck only, no precomputed MIR/loans. rustc_mir_transform/src/lib.rs:427,469,581,827, rustc_borrowck/src/lib.rs:117,320,401, region_infer/region_context.rs:105,867, rustc_mir_dataflow/src/framework/mod.rs:288. Root queues feed per-CFG and region SCC worklists, retain nested propagation and opaque types before stealing promoted MIR. Gate complete lexer, itertools + generic codegen, invalid lifetime, closure, const, drop and unwind oracle. Count queries forced before the boundary.
Candidate C integrate metadata and mono in resident compiler. rustc_metadata/src/rmeta/encoder.rs:641,1490,1939,2482,2617 and rustc_monomorphize/src/partitioning.rs:1156. Parallel definition/MIR materialization then deterministic ordering for global remaps, type shorthands, allocation closure and lazy positions. Host atomic publication and artifact notification rustc_metadata/src/fs.rs:67–107 after delayed-error checks. Metadata-ready unblocks next unit while object generation continues. Gate syn/serde/derive graph with stock clients, dirty generic edits, no early erroneous release, faster observed graph, distinguish readiness vs actual overlap. See E-ac68dfc2.

TASK-056 handoff H-a17fe940 falsified. E-66008582 cold 0.655×, persistent 1.078×, all warm flat CPU/GPU paired ratios ≤0.996, generic execution 17× slower. No cross-slot kernel overlap in four real traces. E-c230042b pristine replays 1.152× LLVM removal, 1.324× broader backend, 1.758× only selected units semantic+backend, 2.839× all semantic+backend. Prioritize original rustc body type/trait checks, MIR build and borrowck across itertools, serde_core, syn and serde_derive, with metadata release dependencies and output code quality. Include critical path from Cargo, linker and unexplained gaps. See candidates/source-confirmation/README.md for original compiler sites.

TASK-057 performance handoff. Fork 415cc6989. E-21f16b63 warm restricted 8192-function stock/GPU 16.287, CPU/GPU 1.107. E-1ea2d26b intermediate compiler builds stock/GPU 0.615 cold and 1.315 warm, CPU/GPU 0.458 and 0.968. Historical 056 suite unchanged. User canceled broad testing. For future release claims, outstanding verification includes final differential, stale publication, exact capacity and relocation-only test after linker PATH fix, sanitizer, timing and release reruns. No induced fatal CUDA context. Other limits include protected visibility, caller-selected retargets or duplicate patch sites before linking, personality addends, .data.rel.ro pointer payloads, SRC4 provenance, duplicate private clones, inactive constant lint coverage and simultaneous RSS. Linked .text checks and physical nonce validation are stronger but trust worker input. No full Rust claim. Prioritize user-directed performance screening.

User now prioritizes broad performance exploration, many candidates and minimal checks. Apply small native proof cases per experimental candidate. Keep full-suite confirmation only for a prospective 2× claim. Original TASK-057 broad reruns explicitly superseded. TASK-063 evaluates the requested layout, concurrency and cross-unit stage designs before the next wave.

Wave 5 TASK-064 through TASK-078 planned only. E-6b180786 CPU 757 vs GPU 766 ms ranked generic. E-da1028cc five indexed streams 2.76× vs serial, twenty repeated compact 5.98×. No overlap in natural Cargo submissions. Select native original rustc resolved/typed HIR, indexed vs pointer and tiled, ready-aware scheduling, startup and quality. PRD and TESTING reserve broad confirmation for finalists. H-f952fb0e H-51baa0af H-3b8afe9a H-b421ee5b H-6d709e44 assessed against linked evidence, H-a17fe940 falsified, H-6d2b20f4 inconclusive. QA, architecture and tooling review corrected provider observability, HIR inference boundary, exported MIR, stock consumer, edit target and dependency ordering. All reviewers GO after revision. No implementation under this task.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Reviewed and recorded one experimental wave of native rustc performance screens. Execution remains separate.
<!-- SECTION:FINAL_SUMMARY:END -->
