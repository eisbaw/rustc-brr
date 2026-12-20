---
id: TASK-001
title: Freeze the GX10 benchmark corpus and profiling protocol
status: Done
assignee:
  - '@corpus'
created_date: '2026-12-20T18:19:00Z'
updated_date: '2026-12-20T18:35:00Z'
labels:
  - baseline
  - gx10
dependencies: []
references:
  - PRD.md
priority: high
ordinal: 1000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Preregister inputs and boundaries for Hyp X-c37a35fe before changing rustc.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Pin a CLI, generic-heavy library, proc-macro workspace, compiler workload and small control with lockfiles, checksums and offline preparation.
- [x] #2 Define clean release, dev, no-op and leaf/public edits. Freeze job counts, flags, cache state, timing and exclusions per PRD.
- [x] #3 Verify identical observable results on two clean repetitions and separate setup from timing.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Freeze five Cargo packages and the GX10 execution protocol. Pin source fingerprints and dependency checksums, verify offline build outputs twice, verify clean rebuilds after deterministic edits, and inject an output mismatch.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Frozen five Cargo drivers and 16 registry packages with SHA-256 lockfile checksums. Prepared all dependencies before offline verification. Output mutation expected 7628 for tiny, got 7627, exit 1. Full verification in progress.

GX10 just prepare succeeded (exit 0) using rsync of benchmarks, Justfile and tools/corpus.*. Precommit review identified overly permissive edit artifact checks. Check exact rebuilt set for both edits and no-op, rerun full local verification.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Five frozen packages with 16 checksummed external crates, exact argv/output and a hashed source tree. Protocol in benchmarks/README.md. GX10 just prepare exited 0. Local nix-shell just corpus exited 0 on all 40 offline dev builds and executions after tightening the edit checks, including two independent clean baselines per workload. Wrong expected stdout and a forced extra dependency rebuild each exited 1 as intended. QA reported just e2e exit 0. Cargo uses target name bench_input for the bench-input library. Use a separate target for clean checks. GX10 control measurements and release validation belong to TASK-003.
<!-- SECTION:FINAL_SUMMARY:END -->
