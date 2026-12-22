---
id: TASK-144
title: Measure original lexer exports in the frozen compiler package
status: In Progress
assignee:
  - '@codex'
created_date: '2026-12-22T08:40:00Z'
updated_date: '2026-12-22T09:14:00Z'
labels:
  - research
  - wave15
  - journey
  - performance
  - cargo
dependencies:
  - TASK-120
  - TASK-142
priority: high
ordinal: 147000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-original-cargo. Build a clean release of the original compiler package under real Cargo using the device's original MIR metadata. Keep clients unchanged. Resolve remaining gates in TASK-115 and both earlier analysis entries.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Exercise no-op, leaf, dependency edit, fresh import and failure recovery. Check input identity, all native requests, panic and drop behavior in stock consumers. Show all host-built crates and any host codegen.
- [ ] #2 Compare CPU, GPU and stock under matched budgets, including cold service and hot trials. Measure the 2x and 10x thresholds, equivalent work, executable runtime, size and peak memory. Keep the five-package claim gated.
- [ ] #3 Replay both policies in a clean GX10 checkout restored from verified bundle and pinned stage1 with one Nix Just command. Require pristine, disabled and matched CPU comparisons, zero no-op requests, consumer edit and API break/repair matching clean edited products. Apply TESTING.md screen and PRD confirmation independently.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-142. E-29d97064 admitted both policies. Set RUSTC_GPU_INTERN and RUSTC_GPU_EXPORT to 1 both at publication and in Cargo dep-info environment. The archive member equals the verified ELF prefix of LRM1. Probe actually called gpu_rust_62 (first_token) instead of legacy erased callback and iterator symbols. Check repaired products against clean edited binaries and guard freshness. Stock downstream CPU specialization still does substantial work.

Re-use the clean pinned lexer-replay workflow with a new original metadata mode. Exercise fresh Cargo builds, stock callbacks, executable quality and memory, invalidation and recovery. Trace CPU work at the client and exclude diagnostics from the timed populations. Prior release audit E-b2c2df0f shows 16 correct callback paths, unequal direct edges and extra codegen.

H-e6362f71. GX10 development screen reached the first live edit then rejected the <= operator in the tokenizer closure at owner 65 block 4. GPU arithmetic opcode 6 is Le. Fixed the private interner in 436345dfd and replayed the failed input successfully under -Zvalidate-mir. Full isolated checkout trial required.
<!-- SECTION:NOTES:END -->
