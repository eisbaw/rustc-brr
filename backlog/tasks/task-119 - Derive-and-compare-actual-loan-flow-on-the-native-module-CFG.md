---
id: TASK-119
title: Derive and compare actual loan flow on the native module CFG
status: Done
assignee: []
created_date: '2026-12-22T05:22:00Z'
updated_date: '2026-12-22T07:03:00Z'
labels:
  - research
  - wave11
  - native
  - regions
dependencies:
  - TASK-116
  - TASK-125
priority: high
ordinal: 122000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-loans to extend the resident direct-local checker from region membership to active loan sets. Port issuance, place overlap, reborrow, kills and invalidation from the fork. Reconstruct the switch edges missing in E-fda72271 on the same CFG. Preserve both input boundaries.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 For the pinned module align every switch outcome and executable CFG location after normalization. Compare loans at matched points against pristine rustc, including reborrow, branch and loop cases. Record unmatched facts and leave parity open for any mismatch. Count unmatched locations both ways. Redirect a successor and omit a kill in offline controls, both must fail.
- [x] #2 Generate constraints and solve on the device in the same submission. No stock facts in production. Verify E0499 and E0502 spans and one valid early loan end. Profile both boundaries and controls on GX10. Require the original invalid lifetime fixture in both policies. Code 95 is unsupported.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-f09ecba9. Establish a separate diagnostic reference from pinned rustc borrows.borrowck.dot. Compare active sets before and after each location. Keep original loan generation and solved facts out of production device compiler input.

E-66d338e7 replays stock CFG, seeds, issuance, overwrites and invalidations separately. CPU and CUDA agree with all 12,128 stock entry/exit pairs. Omitting scope kills causes 3,805 and 3,823 mismatches. E-a7fa61a8 exposed an early lifetime end in the native HIR solver. E-ba4b4836 corrects receiver and parent demand. The unedited native typed replay now pairs 310 loan origins by span, mode and multiplicity, at all issuance checkpoints and 417 calls. Ten edits add 82 issues and 56 calls. All 623 switch outcomes per phase align, 220 swapped targets and one guard redirect rejected, 813/814 LIR outcomes raw, remaining edge infeasible. AC1 open. 77 repeated keys and 5,327 stock / 10,674 native locations outside issue/call comparison. No complete individual place or location mapping.

E-46a2976a then E-f50cdbb6. Checks in the existing obligations kernel use native issued/demand fixed points and temporary region traversal for call operands, guard places, implicit and explicit reborrows and captures. Sixteen rejected submissions over eight bad cases, both policies. Primary ranges match E0499/E0502, E0596 and unnumbered lifetime escape at 2019..2216 (private status 10001). The typed compiler initially accepted illegal mutable access through a shared reference. Fixed and replayed the same input. Ten valid libraries executed from stock rustc. Warm original GPU resolved 5777 vs CPU 1582 us, typed 2797 vs CPU 1402 us. No measured latency win. Keep AC1 open and require full mapping before TASK-120 integration.

TASK-125 supplies place and location identities for the remaining original AC1. Continue validation here with the complete switch, loan and edit controls. Keep the real device checks already exercised by AC2.

E-2309c13b and E-d45d2ab8. Paired 1477 original control intervals. All 623 switch outcomes matched, every swapped destination and one bypass redirect rejected. Omitted cleanup kill failed. 297 stock and 828 native points ungrouped by the initial direct frontier, zero unmatched after path normalization. Compare the ordinal of each stock active-set change to the same transition in its unique matched native interval. Incoming masks reconstructed on full stock CFG with imaginary edges. Seventeen diverging artificial normal edges excluded under explicit proof, four virtual guard retirements and grouped slot prefixes checked. Original plus ten reborrow, branch and loop edits. No stock answers in device computation.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Completed the normalized active-set and executable CFG comparison on the pinned module. The scope is loan flow, switch outcomes and checked place use. Exact order of silent statements, general storage/value parity and optimized downstream metadata remain outside this result.
<!-- SECTION:FINAL_SUMMARY:END -->
