---
id: TASK-166
title: Audit whole graph placement and runtime evidence
status: Done
assignee: []
created_date: '2026-12-22T11:05:00Z'
updated_date: '2026-12-22T12:31:00Z'
labels:
  - research
  - wave18
  - hardening
  - review
dependencies:
  - TASK-163
  - TASK-164
  - TASK-165
priority: high
ordinal: 169000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Check all attempted graph paths including stopped experiments and metadata parity with independent QA and architecture review. Verify trial identities, no hidden artifact reuse, probe policy, overlap, timing, matched controls and Hyp evidence against the actual selected products.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Require auditable controls, retained data and explicit remaining eligibility, coverage and quality gaps. Confirm all attempted negative results remain visible and file residual hardening.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
If dependency admission fails or scale is blocked, audit the failed upstream experiment and explicitly identify blocked arms before replanning. Preserve their open implementation criteria. No successful downstream run may be inferred.

Review the final and failed clean builds, diagnostic timings, worker continuity, dependency receipt lineage, matched control gaps, graph traces and original metadata limits. Independent QA and architecture review requested.

QA verified 9 Hyp asset digests, 248 distinct fresh builds incl concurrency, 992 artifacts and 248 executable hashes. Architecture rechecked 144 archive and metadata pairs, 192 physical records, all 32 probe-policy trials, lease edits, 52 launches and 14.663 ms of single-block execution. E-6ab7012f E-f9fbe50d E-02f855d5 E-c2fe62bc support the negative performance result. Shared scheduling still serializes all 200 lexer kernels on stream 7. E-559b64c7 separate per-thread experiment does overlap. No direct SM counter access. E-ff32725a shrinks tokens and output at fixed upload during concurrent host compiler build. H-8f9d3d24 falsified, no code quality claim. Track call-pair versus multiplicity in TASK-149. Nix research-audit checked 1415 records and 280 assets, including negative trials.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Independent reviews cleared the negative result only. Native GPU coverage and speed remain below target. Both WebAssembly tasks remain paused.
<!-- SECTION:FINAL_SUMMARY:END -->
