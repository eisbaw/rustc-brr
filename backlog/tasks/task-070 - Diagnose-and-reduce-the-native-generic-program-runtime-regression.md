---
id: TASK-070
title: Diagnose and reduce the native generic program runtime regression
status: To Do
assignee: []
created_date: '2026-12-21T20:54:00Z'
updated_date: '2026-12-21T22:14:00Z'
labels:
  - wave5
  - research
  - native
  - quality
dependencies:
  - TASK-058
  - TASK-063
priority: high
ordinal: 73000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/native-quality. E-66008582 reports a 17× execution penalty on generic. Trace generated code through the original rustc MIR and complete native backend. Optimize the whole compiler pipeline without hand-coded application or symbol special cases.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Identify a measured cause of lost performance with disassembly and allocation data. Compare a change to register placement or loop scheduling on two inputs. A deliberate bad result must fail.
- [ ] #2 Compare pristine, materialized LLVM, same indexed CPU and GPU before and after the change on generic. Record loop time, launch time, code size and compile cost. Keep the 1.05 quality gate fixed.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
GX10 E-7869b21c and E-bd242ebe. Eight frontend jobs plus GPU7 on both generic and itertools built in 611 ms vs 1063 ms pristine but execution took 12.76 ms vs 0.72. Keeping GPU7 for itertools and returning the generic executable to CPU LLVM in a second comparison restored execution to ~0.73 ms with build wall 649 ms vs 652 ms matched LLVM. Focus analysis on caller-owned specializations. Full raw timing rows and reproduction commands attached in Hyp.
<!-- SECTION:NOTES:END -->
