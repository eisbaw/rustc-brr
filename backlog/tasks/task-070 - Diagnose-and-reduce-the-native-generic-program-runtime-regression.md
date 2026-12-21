---
id: TASK-070
title: Diagnose and reduce the native generic program runtime regression
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T20:54:00Z'
updated_date: '2026-12-21T23:48:00Z'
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
- [x] #1 Identify a measured cause of lost performance with disassembly and allocation data. Compare a change to register placement or loop scheduling on two inputs. A deliberate bad result must fail.
- [x] #2 Compare pristine, materialized LLVM, same indexed CPU and GPU before and after the change on generic. Record loop time, launch time, code size and compile cost. Keep the 1.05 quality gate fixed.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-9b590130. Use the paired release compilers and full generic graph. Improve GPU7 register placement and frame access with shared CPU/CUDA lowering. Time checked programs at two sizes, retain cold compile and allocation data. Preserve 1.05 quality ceiling and report any failure.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
GX10 E-7869b21c and E-bd242ebe. Eight frontend jobs plus GPU7 on both generic and itertools built in 611 ms vs 1063 ms pristine but execution took 12.76 ms vs 0.72. Keeping GPU7 for itertools and returning the generic executable to CPU LLVM in a second comparison restored execution to ~0.73 ms with build wall 649 ms vs 652 ms matched LLVM. Focus analysis on caller-owned specializations. Full raw timing rows and reproduction commands attached in Hyp.

H-9b590130 and pre-intervention E-f38aa06e. Process CPU time sampling of actual archived executable, input 550. Filter closure and iterator next methods dominate. Among 2,042 samples, 516 point to STUR in the top five functions. Inspect pinning of incoming scalars, stack traffic from checked arithmetic and redundant address formation. Inspect generated frames and allocation stats. Compare from a fresh build before drawing conclusions. Sampling script available from Hyp D-5f730c3c. No perf privilege required.

E-1e750482 varied five host MIR policies. Largest threshold reduced code size 0.9%, but did not change ~140ms process runtime on independent n=225, five trials each. Keep the preregistered default CPU settings and focus on GPU7 wide::allocate + native instruction selection.

E-54535cf8 and E-59f408a0. 66c55a2a7 GPU7 runtime fell from 12.752 to 9.737 ms, wall 673.346 to 670.945 ms, but all four GPU7 policies panicked with a valid custom 65534..=65536 overflow. H-9b590130 falsified despite earlier speed results. Upstream codegen treats inherited multiply overflow as optional in this session. Apply the same predicate before encoding GPU7, check mandatory panic and repeat the same seven arms on daebd531d. H-0e51cb9a is the independent corrected test.

E-d264774d supports corrected hypothesis H-0e51cb9a (second TASK-070 experiment). Release daebd531d fixes optional overflow and required checks survive. Five hot bodies decreased from 805 to 596 instructions. Frame bytes 61696 to 59376, direct placements 355 to 412, eligible spill pool grew. Raw worker and Cargo receipts, 77 builds including warmup, before and after overflow probe, CPU/CUDA exact ELF and linked output. See candidates/native-quality.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Register placement and AArch64 address folding reduced both measured loop times about 23%. GPU7 warm wall 664.5 to 663.5 ms. Runtime still 14.65x stock, fails 1.05. Kept opt-in. Verified release overflow policy and all seven controls on GX10.
<!-- SECTION:FINAL_SUMMARY:END -->
