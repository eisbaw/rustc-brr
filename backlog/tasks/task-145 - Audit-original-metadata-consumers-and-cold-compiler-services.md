---
id: TASK-145
title: Audit original metadata consumers and cold compiler services
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T08:40:00Z'
updated_date: '2026-12-22T09:26:00Z'
labels:
  - research
  - wave15
  - audit
  - hardening
dependencies:
  - TASK-143
priority: high
ordinal: 148000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Reconcile the selected delivery paths with original compiler behavior. Review service startup, toolchain freshness, public ABI, generated code, body export policy, private imported identities, diagnostics and measured wall latency. Independent QA and architecture review.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Audit stock import and reachability in both policies. Exercise one false-positive performance or correctness control per risk and recheck all Hyp data and Backlog references.
- [x] #2 Evaluate remaining CPU-dominated fractions and fixed budget. Keep unsupported language, metadata and runtime claims explicit.
- [x] #3 Review after the original publication attempt. If admitted require TASK-144 and independently reconcile the 34 missing downstream mono rows with original instance keys. Otherwise audit the failed gate and last working control, leaving TASK-120 and TASK-144 open. Retain failures and distinguish screening from confirmation.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-120/142 hardening review. E-b2c2df0f diagnostic IR and mono files lack standalone digests in their invocation manifests. Bind both by hash and verify stale substitution fails. Extend owner+content allocation comparison to same-owner occurrence or site and reject a within-owner exchange. Distinguish the equal-count graph mutation from an executable swap. Record the 26 extra lexer and 39 other keys and unequal direct edges. No claim of identical inlining.

Start the archived original-body and cold-service checks. Audit the clean delivery logs once TASK-144 completes. Include digest-binding for mono and LLVM diagnostics, same-owner allocation control, process startup accounting, worker identity, and request-to-Cargo matching.

H-475f20f0 supported by E-005e1736 and E-2b7b7ca3. GX10 rerun of both policies and source variants passes 54 exact occurrence joins and same-owner mutations. Local Nix just delivery-audit reproduced 480 direct products and 174 Cargo attempts from E-43a7298e, E-99809429 and the refreshed imports, rejecting wrong worker digest, same-directory --extern, crossed receipt, stale diagnostic and allocation changes. QA and architecture GO after amendments. CUDA request fraction 1.44 and 2.56 percent typed and resolved. Stock client through exit alone 114 and 133 ms vs 40.6 ms 10x budget. Warm fixed-schedule no-service ceiling 1.97 and 1.90. No broad equivalence or suite claim.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-005e1736 and E-2b7b7ca3, fresh lexer publication and independent replays. 54 literal site checks per import and all 34 original lexer specializations retained alongside 26 extras. Recomputed 480 direct products and 174 Cargo attempts. Distinct tool and worker pins, call routing, archive selection, startup clocks and memory samples checked. Original consumer and link exceed the 10x budget. QA and architecture GO after exact --extern, worker, startup and allocation checks. All 252 Hyp datasets, 1270 records, 97 documents and 146 Backlog references audited. 132 judgments, one inconclusive paused WebAssembly JIT. Archive omits compilers and Cargo target directories.
<!-- SECTION:FINAL_SUMMARY:END -->
