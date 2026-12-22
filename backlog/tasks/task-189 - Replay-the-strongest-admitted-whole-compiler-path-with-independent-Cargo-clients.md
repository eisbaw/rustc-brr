---
id: TASK-189
title: >-
  Replay the strongest admitted whole compiler path with independent Cargo
  clients
status: To Do
assignee: []
created_date: '2026-12-22T15:57:00Z'
updated_date: '2026-12-22T15:59:00Z'
labels:
  - research
  - wave21
  - native
  - cargo
  - journey
dependencies:
  - TASK-184
priority: high
ordinal: 192000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-admit. Admit from explicit Hyp outcomes including documented rejections. Exercise the strongest usable path without mandatory success of each experiment. Preserve the c7b844e03c compiler and matched CPU variants. Carry TASK-073, TASK-075 and TASK-076 forward for unsupported dependencies and normal developer builds. Before scoring verify distinct TASK-184 through TASK-188 decisions and assets, including rejections with open implementation criteria. Keep a working fallback to c7b844e03c and fork 7cd57601a. Never count that fallback as a raw-source success.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Use a clean GX10 checkout, ordinary Cargo and equal discovery controls. Compare all five fixed packages, counting every unsupported one. Charge setup, cold and warm runs with 1 and 8 fresh targets and independent edits. Check real binaries, metadata, stock callers, no-op rebuilds, stale changes and interruption. Record CPU placement, pressure, trace overlap and equal work. Provide a Nix-shell Just recipe with independent immutable stage1 caches and output roots. Verify mapped driver and worker hashes, Nix, CUDA and profiler versions. Retain per-target raw runtime samples at both widths, including each execution and output.
- [ ] #2 Freeze choice before trials. Compare ratios and critical paths against pristine and matched CPUs, including changed host costs. Require ten balanced pairs, PRD uncertainty, runtime and correctness gates for any proposed win. Keep direct graph and Cargo results distinct.
<!-- AC:END -->
