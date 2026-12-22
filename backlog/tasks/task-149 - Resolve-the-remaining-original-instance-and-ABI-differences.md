---
id: TASK-149
title: Resolve the remaining original instance and ABI differences
status: In Progress
assignee:
  - '@codex'
created_date: '2026-12-22T09:27:00Z'
updated_date: '2026-12-22T15:33:00Z'
labels:
  - research
  - wave16
  - native
  - metadata
  - parity
dependencies:
  - TASK-120
  - TASK-145
priority: high
ordinal: 152000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-inline. Match the pinned rustc cross-crate inlining and simplification rules with resident CUDA transformations over original exports. Reconcile the complete definition and metadata inventories from TASK-114 and both client key sets from E-005e1736. Resolve TASK-067 and TASK-115 gaps without changing the controls.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Trace each extra local and downstream specialization and each missing or additional reachable metadata row. Compare full substitutions, call differences, opaque capture, CTFE, allocation and panic obligations. Keep stock answers diagnostic only and keep host synthesis traps.
- [x] #2 Run both policies on original and edited source, native CPU and GPU. Preserve all original clients, invalid borrow and wrong-parent controls. Require exact specialization keys before closing TASK-067. Time any new device passes and client code quality.
- [x] #3 Independently compare all 26 extra lexer and 39 other keys, exact substitutions, standalone and combined metadata inventories. Keep TASK-067 and TASK-115 open until their own remaining type, loan, CFG, CTFE and ABI criteria pass.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Device code currently makes each unwind pass through an empty resume block. The pinned Rust cost_checker charges 50 for a cleanup and 45 for resume. Check GPU simplification of empty cleanups and redundant blocks first and measure the remaining cross-crate specialization and metadata row differences. Keep earlier LRM1 paths unchanged.

GX10 E-e38d1fa5 supports H-0986a23b. Both source variants, both policies, both schedules preserve stock parents, caller output, panic and rejection controls. 26 empty resume blocks removed, 130 calls, 1280 blocks. GPU 53.952–58.496 us for this pass. 65 extra instance keys drop to 43 (7 lexer and 36 others). Direct calls touching the lexer still differ. The standalone 5262 row identities match. Combined lacks 34 deduced_param_attrs rows out of 5503. No payload claim. TASK-067 and TASK-115 stay open. AC1 needs payload, obligation, original loan, CTFE and residual specialization work. See candidates/lexer-inline.

Rechecked E-e38d1fa5 encoder traces against library/export.rs. All eight original/edited × resolved/typed × CPU/CUDA combined runs record the same 32 of 66 deduced_param_attrs keys. None of the missing 34 are among the 35 REQUIRED LRM1 bodies. Missing local indices 12–18, 22, 26, 40, 42, 45, 49, 50, 60–62, 67, 68 and 70–84. The guard restricts mir_keys and returns empty attributes even on present rows. The pinned encoder iterates mir_keys for this table independently of cross-crate inlining.

E-75e5c435 restores inventory via opt-in device attribute analysis in TASK-164, but 14 of 66 values still differ across both inputs. Validate post-inlining MIR uses, moves, reference escapes, ABI and trimming including potentially stronger annotations before enabling any new attributes. Direct cleanup retains all 43 extra specializations and differing calls. Kept cleanup has 19 instance keys without matched direct callers. Preserve TASK-067 and TASK-115.

TASK-166 hardening. E-75e5c435 direct call deltas refer to distinct caller-callee pairs (multi 13/105, novel 6/58). Record multiplicities too, 19/147 and 10/98 calls respectively. Do not equate observed direct callees with all specializations.

TASK-180 E-05c21fc9 reduced 43 excess key occurrences to 31 with complete direct-caller matches. Mode predicates, Base comparisons, chars, slicing, UTF8, reference equality and Result adapters persist. Stock optimized parameter moves in owners 42,61,83,233,271 conflict with explicit zero device fields. Do not promote these attributes. Retain original type, loan, CFG and CTFE gates in TASK-067 and TASK-115. No runtime win.
<!-- SECTION:NOTES:END -->
