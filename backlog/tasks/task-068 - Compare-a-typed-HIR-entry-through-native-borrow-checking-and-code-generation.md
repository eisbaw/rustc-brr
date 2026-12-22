---
id: TASK-068
title: Compare a typed HIR entry through native borrow checking and code generation
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T20:54:00Z'
updated_date: '2026-12-22T09:25:00Z'
labels:
  - wave5
  - research
  - native
  - mir
dependencies:
  - TASK-066
  - TASK-082
priority: high
ordinal: 71000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/typed-analysis for an independent boundary. Keep host inference explicit. Start before MIR creation and build the full native path through region solving, drop checking, optimization and ELF with per-body and intra-CFG parallelism. Use the same inputs and control protocol as the resolved HIR candidate for later comparison. Measure mechanical host rmeta encoding from completed device facts including exported MIR for codegen and CTFE, opaque types and allocation closure. A tripwire must reject host reanalysis after handoff. Distinguish this from native on-device metadata encoding. Attribute inferred substitutions to the host and verify instances at output.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Use the same lexer, downstream client and invalid lifetime example. Reject prebuilt local MIR and loan answers. Compare diagnostics, native execution and active definitions.
- [x] #2 Include upstream host type checking and all crossing costs. Use the same jobs and CPU controls defined in TESTING.md and record time, memory, queues, output quality and remaining coverage.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-a476bd97. Use the same caller and invalid lifetime test as 067. Permit stock host type checking only before the guarded MIR boundary. Check whether substitutions, adjustment and ownership information improve actual coverage. Measure what still fails.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-a476bd97. Run the existing typed-HIR path against the same whole crate and the reduced lifetime diagnostic from TASK-067. Observe any inference dependencies on local MIR or loans before handoff.

E-625f8dc0 measured the pinned lexer in the frozen compiler package with pristine and disabled rustc. 67 typeck_root, 73 mir_built, 66 mir_borrowck providers, 0 typeck to MIR or loan dependencies observed in either contracted graph. Verify with a provider guard at runtime, since 82857 cache hits lacked a producer in the stock diagnostic.

GX10 E-bbcbe053 falsifies H-a476bd97. Typed HIR passed the local MIR and loan guards and covered all 2190 expression nodes in the auxiliary CFG. 2159 shared adjusted type observations agreed with stock. Only 13/67 roots accepted, first failure Cursor::nth_char. View, renamed struct and branching loan reductions executed, reordered fields and overlapping loans rejected. No full-lifetime analysis or stock-importable rlib. E-28bd659a additionally proves pinned dependencies and wrong sysroot rejection. Leave open.

E-80cd4057 still rejects the complete library. The typed cursor path is a required subset. A complete library also needs genuine Rust layout and metadata. Preserve both ACs.

E-23be38d7 separate borrowed aggregate candidate accepts all seven cursor methods plus constant, first failure derived fmt. It needs a private adapter. Counts cannot be added to the earlier scalar paths. E-e0c7fb3a real Cargo control still fails. Next steps need joint lowering, derived and closure families, real layout, metadata and import.

E-5e2c1d66 and E-70bbf7f3 cover typed first_token with 27 definitions under stock Cargo through a dedicated host ABI and metadata adapter. The whole library, tokenize and loan equivalence remain open. E-0c8ba15a typed packing still costs 24.3 ms.

TASK-101/102/106 typed path now covers tokenize and the first_token graph, E-9447bb7c, E-837e1995, E-4274878b. Whole-library acceptance still open. TASK-108 E-8086e9b9 confirms batch isolation, diagnostics and lifetime guards.

QIN5 typed control E-d544814b, E-511213e7, E-64bfd706, E-86063bba. Same 74-owner module, 71 native bodies, 37 ABI entries, unmodified callers, edit, E0597, overlapping direct loan spans. Host type checking and publication counted. 13 cudaMallocs of 10799924 B total vs 16 of 12462696 B resolved. Only one eligible unit per graph. AC1 remains open. Unsupported static-lifetime case code 95, no general loan inference, four hand-built generic bindings lack upstream instance parity (E-fda72271).

E-f50cdbb6 supersedes the unsupported static bound. The QIN5 and QIN4 workers both diagnose a returned closure retaining an input lifetime despite a static result bound, at the exact primary range. E-ba4b4836 compares all stock switch outcomes and 310 issue checkpoints. Missing original instances, unsolved location identity and incomplete export coverage remain.

Independent clean GX10 clone 2a7a8705bc, E-752b458f. Both upstream entry policies reached real stock callers, visibility error E0603, recovery, edited clean reference and no-op through the restricted launcher. No full coverage credit. E-0a5c1a13 shows four CPU forwarding bodies and 31 original bodies absent from the archive, E-ba4b4836 still lacks complete place and loan mapping. TASK-073 admission remains closed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Typed entry comparison complete on the pinned module. E-f50cdbb6 covers eight invalid cases including the lifetime escape, E-d45d2ab8 covers the remaining normalized places, control and loans. E-29d97064 and E-005e1736 close original generic imports and guard host reanalysis. E-99809429 exercised real Cargo, CPU/GPU timings, memory, stock clients, visibility, editing, panic and recovery. Typed HIR includes host typeck and no prebuilt local MIR or solved loans. Explicit differences include 26 additional downstream lexer mono rows and slower generated code. Comparison only, no claim of general region inference or exact optimized codegen.
<!-- SECTION:FINAL_SUMMARY:END -->
