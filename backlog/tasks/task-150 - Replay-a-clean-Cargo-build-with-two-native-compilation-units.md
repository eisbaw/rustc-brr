---
id: TASK-150
title: Replay a clean Cargo build with two native compilation units
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T09:27:00Z'
updated_date: '2026-12-22T09:54:00Z'
labels:
  - research
  - wave16
  - journey
  - cargo
  - performance
dependencies:
  - TASK-148
priority: high
ordinal: 153000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/original-journey to compare stock, disabled fork, stock client with original GPU lexer, and two native units under matched CPU and GPU. Use a fresh clone and one Nix Just command. Test TASK-149 changes only if admitted, retaining the original control. Preserve the existing five-package gate.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Verify Cargo no-op and both edits including fresh edited comparisons, API break and recovery, panic and drop, consumer probes and dependency tracking. Require explicit proof of which CPU and GPU phases ran, and count worker requests.
- [x] #2 Charge launch to final executable, include linking, time cold and persistent builds, compare runtime, peak memory and size. Record 2x and 10x gaps and separate placement from algorithm changes. If blocked by an unsupported client keep open and supply evidence to the wave audit.
- [x] #3 Use just original-journey from the Nix shell with verified restored bundle, sysroots and current combined workers. Sample three randomized groups after warmup. Charge the first required launch through exit, idle included. Record preparation and shutdown separately. Require exact --extern, worker identities, per-CGU and unwind proof. Prime each edit scenario independently. Compare host prep and link against the 40.6 ms reference budget and the new paired targets.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-79362613. Use clean restored stage1, continuous service start through exit and fresh target. Compare two native units with stock, disabled and native lexer alone. Independent primes and clean edited references. Keep additional stock probes and Linux process-tree memory off the timing path.

GX10 clean checkout 9640935fe9. E-b183741d. 378 Cargo attempts including latency and diagnostic builds, 12 native no-ops zero submissions, stale archive and metadata refused, recovery, E0603 incremental and clean, both edits independently primed and compared to clean products, E0597, forced unwind and original callback controls. Traces, per-CGU proof, metadata, native worker and terminal identities checked across all groups. 228 native library and 178 consumer responses counting CPU and GPU. Stock 395 ms, resolved and typed GPU 229 and 260 ms persistent vs 243 and 262 indexed CPU. Paired 1.684x/1.484x vs stock but 1.020x/1.016x vs matched CPU. Warm gaps to 2x and 10x 36 and 191 ms resolved. Cold stock 388 ms GPU 574 and 594. Separate linker diagnostic 60 and 43 ms alone. Host still prepares optimized consumer MIR, publishes metadata, compiles two other dependencies and links. Shared setup 349 ms, teardown 227 ms, separately prepared external declarations 312 ms and dependencies 461 ms.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
H-79362613 falsified on both milestones. Runtime 3.165/3.192 times stock with 618 kB executable vs 542 kB. PSS sampled at 376/379 MiB vs 201. Warm indexed CPU ratio inconclusive across E-bc951fc9 and E-b183741d. Four-crate package only. Keep full five-package gate unchanged.
<!-- SECTION:FINAL_SUMMARY:END -->
