---
id: TASK-131
title: Drive concurrent independent executables from an actual Cargo workspace
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T07:31:00Z'
updated_date: '2026-12-22T07:43:00Z'
labels:
  - research
  - wave13
  - native
  - journey
  - concurrency
dependencies:
  - TASK-126
  - TASK-129
priority: high
ordinal: 134000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/compiler-workspace. Test a supplemental Cargo workspace with distinct independent user executables and a common real lexer using the verified native path. Target natural overlap between requests. Preserve the frozen suite separately. Use the existing LPB1 limits until TASK-120 integrates original metadata. Never defeat dependency ordering or credit a direct rustc replay as a Cargo build.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 One Cargo invocation builds and executes eight independent binary targets with distinct package or target identities, one shared lexer dependency and one GPU service. Compare serialized requests, concurrent streams, pristine, disabled and indexed CPU. Attribute CPU-only work and measure readiness, queueing, kernel overlap and end-to-end cold and persistent latency with actual Cargo job limits on GX10.
- [x] #2 Verify clean build, no-op zero requests, single changed consumer, dependency change and recovery, each against independently fresh output. Preserve argument, artifact and worker identity for simultaneous requests. Reconcile grouped vs stream hypotheses, output quality and the unchanged original coverage gates.
- [x] #3 Use concurrent host dispatch with isolated compiler sessions and per-unit paths, one persistent archive pin shared across sessions and eight distinct request-to-artifact bindings. Measure Cargo dependency readiness and GPU arrivals separately. Test a crossed response with healthy peer recovery. Retain the same host concurrency and slot count for both GPU controls.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
The serial lock affects only GPU7 consumer compilation. Require zero GPU7 overlap there. Treat zero overlap in the concurrent configuration as a valid negative result. Confirm a single lexer publication and test pin retention during a leaf rebuild in a different compiler session. Record command, worker and linkage identities in isolated paths.

User chose the eight-target Cargo run first, followed by original MIR. Use one cargo build --package compiler on a supplemental source copy with eight [[bin]] targets. Keep the existing graph source as one bin and give seven consumers distinct changes to the sum. One LPB1 typed path feeding eight GPU7 requests.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-b5b61f17 and E-a015c2e3. Eight actual Cargo targets, common lexer and one CUDA context. Six traces, 82 final Cargo builds including expected failures. Overlap peaks 6/4/5 vs serial 1/1/1. Warm paired 1.496x pristine, 1.009x serial, 1.056x indexed CPU. Cold 0.603x pristine. Programs take 2.397 to 2.507 times pristine. H-1771e3c2 supported narrowly for the paired warm screen. No proven repeatable GPU advantage, no 2x or quality win. The earlier grouped synthetic libraries lost to CPU. Here even eight dependency-eligible Cargo targets submit across 23.254 ms median. Publication is a readiness proxy. All leaf, API, repair, zero-call noop, crossed-response and peer checks passed. Original metadata remains open. QA and architecture GO after adding eight error checks.
<!-- SECTION:FINAL_SUMMARY:END -->
