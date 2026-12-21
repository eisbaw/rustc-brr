---
id: TASK-049
title: Compile Rust library interfaces and native objects together from raw source
status: To Do
assignee: []
created_date: '2026-12-21T10:40:00Z'
updated_date: '2026-12-21T10:43:00Z'
labels:
  - wave4
  - whole-crate
  - compiler
  - metadata
dependencies:
  - TASK-048
priority: high
ordinal: 50000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
E-71e4e698 achieved 16.225× for warm object generation with no metadata. In candidates/source-rlib use the fork and one GPU-resident source compiler to produce a typed public interface and the native definitions together. Translate the finished interface to the pinned rustc metadata format. Keep any host encoding purely mechanical and document its cost. Internal experimental format only.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Build the unchanged inventory library and the 512-function library from source into rlibs. An independently compiled rustc client must import them by normal Rust paths, link and execute every export without generated extern declarations. Match the independent models and reject wrong arities and types.
- [ ] #2 Trace the original input, device-owned interface and object, and metadata publication. Guard all host body processing, including metadata-only invocations. Prove a stale interface or mismatched symbol fails before accepting a result. Report costs and unsupported syntax in Hyp.
- [ ] #3 Bind rmeta, dep-info, archive and ELF to one crate disambiguator, input and profile. Verify normal --emit=dep-info,metadata,link and metadata-only requests with stale and invalid invocations, including a target alias. On infeasibility retain the smallest failure and return to planning without silently running host body queries.
<!-- AC:END -->
