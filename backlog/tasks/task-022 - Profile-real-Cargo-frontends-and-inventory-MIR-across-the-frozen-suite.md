---
id: TASK-022
title: Profile real Cargo frontends and inventory MIR across the frozen suite
status: Done
assignee:
  - '@profile2'
created_date: '2026-12-20T21:53:00Z'
updated_date: '2026-12-20T22:04:00Z'
labels:
  - wave2
  - profiling
  - frontend
dependencies:
  - TASK-021
priority: high
ordinal: 22000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Locate work large enough for a 2× build win. Instrument separately from latency. Use existing control, self-profile and Cargo traces on GX10. Establish a reusable profiling command and real input inventory for the new candidates. See TESTING.md.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Run fresh release diagnostics on all five packages. Separate frontend, MIR construction, borrow checking, MIR preparation, mono, LLVM and link where observable. Attribute overlapping work once and retain unknowns.
- [x] #2 Measure the available parallel work across crates, functions and blocks using actual MIR or query data. Store profile hashes, counts, candidate opportunities and a sensitivity model in Hyp. Reject missing or mismatched traces.
- [x] #3 Retain machine-readable per-body MIR CFGs for GPU analysis with stable crate/body identity and explicit exclusions. Pin alternate candidate headers and workloads, reject stale source/binary or compiler-role mismatches. Allow verified fork profiling without silently resetting RUSTC to pristine.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Trace Cargo default events, partition frontend/MIR regions, replay observed critical paths and capture separate post-cleanup MIR graph dumps. Validate source and role identities and preserve reproducible inputs for GPU graph experiments.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
GX10 just inventory runs/inventory022-v3 exited 0 for each pristine trace/dump pair. Unit counts include six build scripts. Count only linked profiles after explicitly excluding Cargo target and proc_macro2 metadata probes, which invalidated the initial strict count. Profiles gated by compiler, artifact, name, PID and clean rebuild. just inventory runs/inventory022-fork --role candidate --rustflags=-Cpanic=abort exited 0 for all five. Both builds used the fork and requested panic mode. Its inventory SHA-256 is 84cbc62349d14adcfffd2acf75da08af496a9aa542c1c523c8b24998ce6fb812. Tiny fell from 18 blocks to 15 as expected. Unverified GPU settings rejected. just worker batch flat exited 0 on GX10. The running service and verified worker agreed on native fingerprint 042dff0ceb65. Local regression checks covered stale headers with identical binary, role and settings mismatches, missing dump flags and malformed graphs. QA reported just test 17/17 and just e2e exit 0.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
GX10 runs/inventory022-v3/<package>/mir/graphs.jsonl retains 9810 post-cleanup bodies with 110350 blocks, including cleanup and explicit disconnected block lists. See benchmarks/README.md for schema and exclusions. Hyp H-3502b72e and D-65adaca6 retain profile hashes, counts and sensitivity estimates. Zero-cost backend replay 1.332×, early stages 1.572×, combined 2.752×. Actual acceleration remains to be measured.
<!-- SECTION:FINAL_SUMMARY:END -->
