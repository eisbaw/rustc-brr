---
id: TASK-126
title: Exercise the widest verified native compiler graph through Cargo edits
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T06:26:00Z'
updated_date: '2026-12-22T07:19:00Z'
labels:
  - research
  - wave12
  - journey
  - cargo
dependencies:
  - TASK-124
  - TASK-125
priority: high
ordinal: 129000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/compiler-replay. Revisit TASK-119, TASK-120, TASK-115 and the original TASK-067 to TASK-069 gates. Only admit validated native MIR for original metadata. Compare the strongest new executable integration with the existing isolated control. If a candidate fails after actual attempts, use Backlog to depend only on completed foundations and name the omitted region explicitly. No credit for replaying an unchanged baseline alone.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Repeat the clean GX10 journey on the frozen compiler graph with pristine, disabled and indexed CPU controls. Exercise a real consumer edit, library edit, dependency invalidation, no-op, negative and recovery. Confirm actual worker requests, native execution, output identity and stale rejection.
- [x] #2 Report end-to-end times, generated runtime and size, startup, resource limits and which coverage checks are still unmet. Keep TASK-073 admission closed until original requirements hold.
- [x] #3 A consumer-only edit rebuilds only the binary. Verify a fresh edited reference independently for each library and consumer edit. No-op must make zero worker requests. Treat three pairs as exploratory and keep PRD confirmation thresholds. Credit only newly exercised integrations.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Retain startup accounting, target isolation and link input hashes. Change an exported API without changing .text, verify actual dependency invalidation against clean references. Without TASK-120 allow explicitly partial trials only.

TASK-124 and TASK-125 now passed. Exercise the widest validated native code-generation graph after the genuine TASK-120 attempt E-0a5c1a13. Use the existing explicitly partial LPB1 metadata policy. TASK-120, TASK-115 and TASK-067 through TASK-069 remain open for original optimized bodies and specialization. No change to TASK-073 admission. Test program-only and library-only edits with pristine references and no-op behavior.

H-b6912713, E-96865baa. Three failed GX10 environment trials exposed consumer no-op and library invalidation bugs, then a duplicate input alias. d3f48435 supplies one worker identity and digest across Cargo, lexer publication and program. The new pilot passed edits. Restore the clean clone for the recorded comparison. Keep the 2x, matched CPU and runtime gates separate.

Clean checkout d3f48435 GX10 just compiler-replay E-6ad3d8eb, development E-433fd95d. Verified 262 Cargo attempts and independently reconciled 252 physical requests, 136 GPU. Three paired groups covered consumer-only and library-only edits with independent stock references, API privacy diagnostic despite unchanged instructions, repair, 18 no-ops with zero dispatches and four stale substitutions rejected then recovered. Setup, per-mode totals, executable size, process RSS and CUDA pool bounds in evidence. H-b6912713 falsified. Paired GPU warm 1.489/1.496x, consumer 0.999/1.331x and library 1.730/1.551x. Steady runtime 2.336/2.380x stock time. CPU still provides consumer MIR, linking and four LPB1 forwarders. No original generic MIR credit, no TASK-073 admission.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Both native stages passed the explicitly partial replay including edits. Device work cannot alone close the measured 2x gap on this graph. Original optimized body and full publication gates remain open.
<!-- SECTION:FINAL_SUMMARY:END -->
