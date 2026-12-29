---
id: DRAFT-001
title: 'Harden rustc-brr: leftovers of the reviews of 2026-12-29'
status: Draft
assignee: []
created_date: '2026-12-29T08:07:00Z'
labels:
  - rustc-brr
  - hardening
dependencies: []
priority: low
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Rare faults and gaps that the QA and architecture reviews of the release version found and that do not block it. All are listed as limits in candidates/rustc-brr/README.md, or are not known to happen in a real project.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A build script that fails below an outer make never costs it a job slot (6 of 600 failing builds did; idea: the HelperThread of the crate jobserver)
- [ ] #2 Below an outer make -jN, a script on the longest path gets no more slots than N (is_critical, ScriptSlots)
- [ ] #3 CC that a build script sets for another Cargo is used, although it inherits CC_<host>
- [ ] #4 brr-cc gives out no old object if a header that is found first appears, or a file for .incbin changes, between two equal compilations
- [ ] #5 Only the pieces that a compiler has taken from the pool are writable for it (PROT_NONE and mprotect), if that costs nothing
- [ ] #6 Tested: a jobserver of the fifo kind (make 4.4), and /proc mounted with hidepid
<!-- AC:END -->
