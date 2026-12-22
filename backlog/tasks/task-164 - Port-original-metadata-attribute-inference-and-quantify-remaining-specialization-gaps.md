---
id: TASK-164
title: >-
  Port original metadata attribute inference and quantify remaining
  specialization gaps
status: Done
assignee: []
created_date: '2026-12-22T11:05:00Z'
updated_date: '2026-12-22T12:12:00Z'
labels:
  - research
  - wave18
  - native
  - metadata
  - parity
dependencies:
  - TASK-153
priority: high
ordinal: 167000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-attributes. Continue TASK-149 from the 34 missing deduced_param_attrs rows and 43 extra specializations. Derive attribute inputs over exported original MIR on device. Follow the actual pinned encoder and inliner, keeping reference answers diagnostic only. Preserve the Cargo cleanup mode tracking.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Compare the 34 missing entries by owner and payload, quantify specialization and direct call differences on both stock clients, test original and edited source, invalid loans and forced cleanup. Report all mismatches. Do not close TASK-067, TASK-115 or TASK-149 on row counts alone.
- [x] #2 Measure GX10 CPU and CUDA pass cost and generated program runtime. Detect any host substitute and fail closed on unsupported owners.
- [x] #3 Record unexpected as well as missing attributes by owner and substitutions. Compare with and without cleanup selection. Trace the seven lexer and 36 other extra keys and apply the existing program runtime limit.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
The 34 absent owners are outside the current 35 exported MIR bodies (TASK-149). Derive parameter usage over the complete set of 66 eligible owners, including internal non-exported functions. Keep metadata table eligibility independent of availability for downstream inlining. Compare the 32 present payloads too. No fabricated empty rows.

H-8f9d3d24 F-c9b36335. Compare published payloads including non-inlined functions to an independent stock metadata import. Device records travel in the same sealed terminal transfer as ELF and original MIR.

GX10 pinned release just lexer-attributes H-8f9d3d24 falsified, D-66dec57d E-75e5c435. CUDA and matched CPU each publish 66/66 owners with identical values on original and edited source, both policies and cleanup choices, 14 wrong versus stock. Legacy 34 missing, 21/32 present values wrong. Inference reads reachable input instructions before exported cleanup, not post-optimization semantics. Direct extra keys 7 lexer + 36 other, all mapped to callers. Kept cleanup 26 + 39, 19 unresolved call matches. Direct attribute pass median of four traced launches 379.168 us vs median of four warm CPU medians 66.576 us including logging. Original resolved direct CUDA multi and novel launch ratios 1.130/1.084, no CUDA variant meets 1.05 upper confidence bound. Invalid loans and publication controls rejected.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Measured and rejected exact attribute parity on GX10. Opt-in research path only. Values can be unsafe for optimization, so never select by default. TASK-149 remains open.
<!-- SECTION:FINAL_SUMMARY:END -->
