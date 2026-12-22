---
id: TASK-185
title: >-
  Compile original Rust syntax and generated definitions into the resident
  device graph
status: To Do
assignee: []
created_date: '2026-12-22T15:57:00Z'
updated_date: '2026-12-22T15:59:00Z'
labels:
  - research
  - wave21
  - native
  - cuda
  - frontend
dependencies:
  - TASK-183
priority: high
ordinal: 188000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-source-graph. Continue TASK-171 and TASK-178 from the first blocked source node. Move expansion, resolution and expression construction together into indexed device arenas. Feed the resident inference, MIR and object path with no host-supplied local answers. Keep the 11-body private scalar executable as the prior control.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compile the original three Rust files and a fresh edit through the full graph. Compare all 74 original owners, generated Clone, signatures, expressions, substitutions, closure captures and loans against an independent pinned oracle. Include a renamed binding, invalid import and escaping reference. Inspect cold and warm opens and packets with the TASK-171 allowlist. Reject hard-coded paths, reply tables and injected projections. Include previously unseen branch, closure and public type edits. Derive a separate stock inventory per edit and require a new generated owner beyond the two fieldless Clone cases.
- [ ] #2 Demonstrate device inference and MIR through a native artifact beyond the 11 original bodies including generated code. Compare GX10 with identical CPU data layout and the projected path including transfers and remaining metadata. Report the first rejection, all affected owners and mismatched diagnostics. Keep original admission work open unless the full criteria pass.
<!-- AC:END -->
