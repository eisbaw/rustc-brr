---
id: TASK-193
title: Parallelize identifier validation in the four-crate source compiler
status: Done
assignee: []
created_date: '2026-12-22T23:01:00Z'
updated_date: '2026-12-22T23:05:00Z'
labels:
  - research
  - native
  - cuda
  - compiler
dependencies: []
priority: high
ordinal: 196000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-ident. Follow up TASK-186 and TASK-188. The eight-build profile shows 591 us per Unicode resolution kernel. Parallelize the repeated name checks inside the existing source graph and measure complete builds on GX10.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Compare single and eight target native builds against the prior GPU and matched CPU. Keep the four-unit edit suite, check identifier rejection and require byte-identical executables. Verify no intermediate host transfers.
- [x] #2 Report separate trace medians for resolution, indexing and whole source publication including startup. Record the observed limits in Hyp and retain a negative decision if necessary.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
b2a8930e H-b3029852 E-afbfc786 GX10 just graph-ident. Same code for CPU and CUDA identifier checks, prior and candidate byte agreement, 64 stock comparisons plus QEMU. Reserved match rejected with sibling. Eight-target Unicode resolution 626.479 to 229.408 us, index 3.248 to 20.240 us. Earlier dependency completion in 15/16 new warm trace graphs, lexer finishes 1089 us later at median. Total eight-build wall 3.819 to 3.829 ms warm, 271.918 to 275.609 ms cold. Paired elapsed 1.003. Single warm 1.395 to 1.387. Keep register worker as control. No admission for speed.
<!-- SECTION:NOTES:END -->
