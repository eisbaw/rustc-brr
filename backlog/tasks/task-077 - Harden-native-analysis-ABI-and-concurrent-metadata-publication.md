---
id: TASK-077
title: Harden native analysis, ABI and concurrent metadata publication
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T20:55:00Z'
updated_date: '2026-12-22T00:10:00Z'
labels:
  - wave5
  - research
  - hardening
  - review
dependencies:
  - TASK-066
  - TASK-070
  - TASK-071
  - TASK-072
priority: high
ordinal: 80000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Review the leading native compiler design and any deferred findings from TASK-057 and this wave. Keep the scope proportional to a proof of concept. Reserve broad fuzzing, sanitizer sweeps and suite reruns for a potential release claim.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Check the most consequential failure at each new boundary with one focused mutation. Include hidden host work, stale early publication and invalid native results. Fix demonstrated failures and preserve residual risks.
- [x] #2 Audit documented commands, source ownership and timing claims. Update technical limits and link unresolved issues to evidence. Keep hardening out of other candidate screens.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Resolve the witnessed E0382 mistake on both CPU and native device schedules. Fix the four QIN1 projection guards. Verify stock, no output on error and no hidden callbacks. Audit current workflows and timing claims, retaining explicit limits on metadata and ABI. Use E-2fbe348e for the concurrent SRC2 case.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-079 focused follow-up for next rustc fork build. In compiler/rustc_driver_impl/src/gpu/whole/source.rs add a distinct explanation for diagnostic 13 from the new source constant resolver and exercise an SRC1 cycle. The old direct object wrapper rejects with an unknown diagnostic. SRC2 correctly reports code 13. Recheck user-readable errors, memory limits and invalid paths. TASK-064 recorded profile-local keys and incomplete cross-thread ancestry. Do not equate projected widths with live dispatch.

TASK-066 review. Projected path-argument check normalizes elided lifetime tag 5 to 1. Mutate its elision, a constant owner and the externally supplied crate identity independently. Trusted transport probe is not a verifier for arbitrary files.

H-6d2b20f4 now supported for 5ad67ef59 with worker 6ffe7a395fba. E-53745722 covered stale native reply, SRC2 and SRC3, fragment capacity, healthy peers and three CUDA sanitizers with same release identities as E-61bdd16b. No repeated broad run required for the existing prototype. The new analysis boundaries still need their own fault probes.

TASK-067 explicit generic call bug found by review and corrected in the candidate with a negative checked for no replacement. Remaining limits documented in candidates/resident-analysis/README.md. Recheck external method identity, lossy substitutions, autoref and the narrow loan paths before broadening.

Early re-plan route per TASK-078. Both analysis paths failed the release Cargo journey in E-0dbf5144. Harden the boundaries actually delivered. Retain unpublished metadata and ABI gaps explicitly, with a stale release probe on the existing metadata implementation. TASK-076 deferred until a usable pre-MIR entry exists.

GX10 E-12124500 is a correctness blocker. Stock E0382 at byte 68 of runs/semantic77/move/lib.rs. Both QIN2/3 emitted the same ELF on CPU and CUDA. Bindings track moves for generic Param but fieldless enums are treated like Copy. H-34090dd5 requires fixing per-binding ownership with branch state joins, preserving non-consuming discriminant matches. Exercise double move, branch-exclusive transfer, conditional use after move and valid controls. Check the existing Mode and direct loan cases. Negative witness and command in Hyp D-2658dc4e.

E-712ce9ca fixed SRC1 code 13 on daebd531d and verified same cycle rejected before and after with correct line and column on the fixed release. E-54535cf8 identified the respected release overflow policy in rustc_codegen_ssa was absent from GPU7. Matched release repeat now checks wrapping, explicit checked_mul, mandatory division panic and unsupported checked mode. The shared driver message alone does not distinguish every flag that can reject a checked session.

H-b28ccfdb and pretest E-062eaf52. GX10 projection77-bnqmrty7 admitted an independently changed constant parent, elided lifetime tag and unicode_xid stable ID and hash (four changes in isolation). Read Lifetime syntax from upstream HIR, anon-const parent from definition paths, plus external identity and hash from dev rustc -Zls=root on the actual input rmeta. Validate in the diagnostic inventory. Keep harness-only comparisons out of the measured path.

GX10 E-2fbe348e. Stale SRC2 submission with fresh checksums rejected before metadata and linking in both modes. Actual stock caller links to new export and fails against old archive. Concurrent clients agreed on request and reply, stock program printed 9 then 13. Original cross-mode byte identity check failed on crate hash. Confirmed pristine rustc itself emits different crate hashes across these distinct --emit modes. Compared against serial publication with matched mode. No QIN2/3 metadata implementation yet.

GX10 E-80cd4057 fixes and rechecks the E-12124500 E0382 defect. Isolated move primary spans match. Two bad arms report first versus second and captures conservatively fail. No general Copy selection, drop glue or projected moves. E-a36da26c rejects all E-062eaf52 mutations against upstream HIR and actual dev rmeta. E-0ba70964 catches an external method collision. Rechecked provider traps and full input refusals, explicit generic mismatch, direct loans and all classifier values. E-2fbe348e covers host-encoded early metadata only. Verified README commands and updated scope and timing including E-e7609a94. Native analysis ABI still internal and trusted. No broad release claim. Architecture and QA GO.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Fixed binding ownership and the diagnostic HIR projection guards. Both native and matched CPU schedules suppress invalid object publication. Recorded remaining unsupported semantics and actual measured boundaries.
<!-- SECTION:FINAL_SUMMARY:END -->
