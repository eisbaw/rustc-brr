---
id: TASK-174
title: Audit native source and resident worker controls against clean replay evidence
status: Done
assignee: []
created_date: '2026-12-22T12:32:00Z'
updated_date: '2026-12-22T13:58:00Z'
labels:
  - research
  - wave19
  - hardening
  - review
dependencies:
  - TASK-173
priority: high
ordinal: 177000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Review the measured candidates including negative results. Reconcile CPU activity, source-only claims, worker identities, overlap, timing, metadata, edits and code quality against retained traces and artifacts.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Require parallel architecture and independent QA review. Record unsupported language features, gaps against the PRD, review fixes and unresolved implementation work.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Independent QA and architecture review of E-23cbae3c verified 705 fresh timed targets including warmups, 4935 artifact digests, 2256 unit receipts and 1494 physical launches across six separate timelines. Course correction for CPU placement under H-22d8c13f F-3c1cf050. Compare direct CPU and CUDA variants on equal eight-core sets using a separate instrumented warmup.

H-22d8c13f. First placement diagnostic graph-resident-aknjw66t, paired alternating pools 0–3 and 10–13 versus 5–8 and 15–18. During the eight-target trial full memory pressure avg10 was 33.39% (avg60 16.72%) and stock times exceeded 3 s. Preserve as a pressured run. Repeat only primary indexed arms and stock with separate persistent services and system PSI before and after each sample, same core sets and timings, to isolate capacity at lower resident memory. No selection on speed.

Parallel architecture and QA review GO for the scope of the negative result. Latest b9b4747 E-5405a85e verified 1080 fresh executables, 6480 dependency files, 3456 physical candidate receipts and 1494 kernel launches across six exported timelines. Raw Nsight databases remain on GX10. Transfer direction accounted for including DSO and mapped writes. One-target CUDA service cost 9.216–9.607 ms more in every warm pair. Apparent 1.040x overall came from less time outside service. Expanded cold rounds, corrected through-exit clock, nonce and variant, metadata, discovery and interruption controls. Corrected rounding on E-69883600 and falsification wording on E-23cbae3c.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-cb5a81bc misses H-22d8c13f at eight targets under memory pressure. Lower-pressure E-6217bc10, four diagnostic pairs with eight fast cores, one target CPU 152.046 vs CUDA 162.345 ms and eight 202.105 vs 262.441. Reproduce from script in results.json. All 200 indexed lexer kernels share one stream despite four threads. Host projection and program MIR, nonidentical metadata, code quality, 43 excess specializations and 14 attribute discrepancies remain. E-78e7a5e1 types zero raw owners. No complete source compiler, 2x suite or 10x win. TASK-067, TASK-069, TASK-115, TASK-149 and TASK-171 remain open. No TASK-073 admission.
<!-- SECTION:FINAL_SUMMARY:END -->
