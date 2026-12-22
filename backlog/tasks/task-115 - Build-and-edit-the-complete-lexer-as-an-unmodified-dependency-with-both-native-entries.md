---
id: TASK-115
title: >-
  Build and edit the complete lexer as an unmodified dependency with both native
  entries
status: In Progress
assignee:
  - '@codex'
created_date: '2026-12-22T03:40:00Z'
updated_date: '2026-12-22T09:25:00Z'
labels:
  - research
  - wave10
  - journey
  - cargo
dependencies:
  - TASK-112
  - TASK-113
  - TASK-114
priority: high
ordinal: 118000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-library to connect TASK-112 and TASK-113 through the mechanical metadata publisher to an unchanged stock consumer, the complete frozen compiler package and a fresh generic caller. Revisit original TASK-067, TASK-068, TASK-069 directly.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Exercise all original acceptance checks for the two full library paths. Include generic specialization from emitted MIR, stock runtime and panic behavior, separate metadata requests, API break and repair, no-op, semantic edit, provider refusal, wrong object and live recovery. Do not close upstream tasks for partial delivery.
- [x] #2 Compare clean and edit costs on GX10 against pristine, disabled and matched CPU for each policy, including all startup, production guard and host costs. Attribute readiness and actual eligible overlap. Report both thresholds, preserve negative results and update the TASK-073 eligibility decision.
- [ ] #3 Implement the complete Rust ABI and closure of missing rows from TASK-114 for both boundaries, including opaque types, exported codegen and CTFE MIR and reachable allocations. Keep guards through publication.
- [x] #4 Freeze the combined rlib before generating a new generic consumer. Trace downstream CPU specialization from imported MIR and native archive member selection. Removing required exported MIR must break the consumer. Reject a borrowed iterator escape.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Use E-54505087 full/link and full/metadata inventory and raw row dumps separately. 384 original versus 119 projected definitions, 35 optimized MIR, one trivial const, 53 reachable allocations in combined, no full generic symbol exports, nine concrete. Retain the IPB1 stale-packet control including same-scope replay. Resolve remaining projection, dependency ABI and unwind differences explicitly.

GX10 paired release fork e138e26be. E-fe68533e, E-511213e7, E-64bfd706 and E-86063bba verify two policies, standalone/combined publication, frozen Cargo and new generic consumers, MIR removal refusal, panic and drop checks, probes, edit, break, repair, no-op and recovery. GPU emits 37 ABI entries for 71 functions. Just one eligible unit. Best completed steady GPU service 1.509x, program 2.072x stock time, matched CPU build 1.574x. Both gates miss. Original parity is open. E-fda72271 found 34 missing client mono rows and 142 unpaired switches. Host produces 4 forwarding MIR bodies, 1 trivial constant, no reachable allocations in that representation instead of original 35 MIR and 53 allocations. TASK-073 remains ineligible until original coverage and delivery tasks pass.

Independent clean GX10 clone 2a7a8705bc, E-752b458f. Both upstream entry policies reached real stock callers, visibility error E0603, recovery, edited clean reference and no-op through the restricted launcher. No full coverage credit. E-0a5c1a13 shows four CPU forwarding bodies and 31 original bodies absent from the archive, E-ba4b4836 still lacks complete place and loan mapping. TASK-073 admission remains closed.

E-005e1736 and E-99809429 now cover stock import, execution, all original optimized bodies, scalar, 54 allocation occurrences, original callbacks, visibility, edits and recovery. Remains open for a complete row inventory vs E-54505087, exact monomorphization policy, and TASK-067 integration. The stock client now specializes directly. Preserve the extra 65 mono keys and changed call edges in the comparison.
<!-- SECTION:NOTES:END -->
