---
id: TASK-164
title: >-
  Port original metadata attribute inference and quantify remaining
  specialization gaps
status: To Do
assignee: []
created_date: '2026-12-22T11:05:00Z'
updated_date: '2026-12-22T11:06:00Z'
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
- [ ] #1 Compare the 34 missing entries by owner and payload, quantify specialization and direct call differences on both stock clients, test original and edited source, invalid loans and forced cleanup. Report all mismatches. Do not close TASK-067, TASK-115 or TASK-149 on row counts alone.
- [ ] #2 Measure GX10 CPU and CUDA pass cost and generated program runtime. Detect any host substitute and fail closed on unsupported owners.
- [ ] #3 Record unexpected as well as missing attributes by owner and substitutions. Compare with and without cleanup selection. Trace the seven lexer and 36 other extra keys and apply the existing program runtime limit.
<!-- AC:END -->
