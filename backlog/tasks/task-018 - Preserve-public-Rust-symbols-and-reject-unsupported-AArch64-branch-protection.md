---
id: TASK-018
title: Preserve public Rust symbols and reject unsupported AArch64 branch protection
status: Done
assignee:
  - '@symbols'
created_date: '2026-12-20T19:50:00Z'
updated_date: '2026-12-20T20:16:00Z'
labels:
  - hardening
  - correctness
  - resident-mir
dependencies: []
priority: high
ordinal: 18000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
At bb9ade8 the driver identifies only explicit unmangled roots and may silently omit public Rust-ABI functions, including reachable non-generics with external linkage. The device selector also lacks AArch64 branch protection. Reproduce both against the pinned stock compiler, then reject unsupported requests before dispatch or provide parity. Keep ordinary Cargo metadata and mixed builds consistent.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Add a native object regression for #[inline(never)] pub fn api(x:u64)->u64{x+1} alongside a C export, both called and independent. Compare stock readelf global symbols and require matching GPU symbols and ABI or explicit failure with no object. Keep private helpers working.
- [x] #2 Compare stock -Zbranch-protection=bti disassembly on GX10 and require the selected GPU path to honor the request or reject it explicitly before emitting. Test ordinary default compilation remains correct.
- [x] #3 Pin these checks in executable tests and update supported contract docs. Re-run edited Cargo and O0/O3 native controls.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Reproduce the silent symbol loss on GX10. Compare readelf and BTI entry disassembly with stock rustc, pin regression tests and align object mode with the proven export contract. Rebuild both GX10 forks, verify the bundle and rerun native and Cargo tests.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
GX10 runs/symbols-before-hsRPVu reproduced both failures at a7df9521d. Stock emits global mangled api. The fork omits the unused export and marks the called one local. Stock BTI emits d503245f and the existing branch protection check rejects it. GPU4 already supports variable names so preserve non-generic #[inline(never)] public Rust roots with scalar u64 arguments and returns, fail closed for other public signatures.

Fork 00a031d06 now roots scalar Rust exports using rustc-generated names. On GX10 the pristine and development LLVM compilers differed in the crate disambiguator, consistent with StableCrateId hashing the compiler version. Test raw parity with same-fork LLVM and link both stock and fork symbols to separate native Rust callers. BTI is inspected only on an unlinked stock object with the ABI mismatch flag needed for the unprotected sysroot. Leave the sysroot and application builds unchanged.

GX10 just candidate, just worker, just batch flat, just oracle --worker, just coverage, just cargo-gpu and the release compiler ABI replay all exited 0. Bundle restored cleanly. Local QA just e2e exited 0 before both commits. Parent just test passed 9/9. QA and architecture approved. No sanitizer results. Hyp E-651e2258 retains readelf output, rejection cases, paths and hashes. The unary example still takes 60 bytes vs LLVM 8 and does not receive frameless O3 selection.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Fork 00a031d06 now emits mangled public scalar Rust roots even without a local caller. Preserved explicit no-inline calls to public roots. Reused the existing BTI rejection and verified it against stock disassembly. Coverage now tests symbol visibility, linked Rust callers and unsupported public signatures, plus an ordinary GPU dependency exporting a Rust function.
<!-- SECTION:FINAL_SUMMARY:END -->
