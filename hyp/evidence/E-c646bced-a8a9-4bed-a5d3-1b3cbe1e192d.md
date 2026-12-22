---
id: E-c646bced-a8a9-4bed-a5d3-1b3cbe1e192d
title: Pretest found two duplicate locals in a nested boolean branch despite identical executed output
tags: []
data:
- D-7c8c9aaa-cac7-4647-ac3e-92135620cf99
archived: false
created_at: 2026-12-22T14:50:02.620770215+00:00
updated_at: 2026-12-22T14:50:02.620780874+00:00
kind: evidence
source: GX10 diagnostic workspace graph-resident-7eu1etcy from failed pretest graph-resident-kii62ag2. Terminal LDF1 facts, native objects, original QIN4 and publication records for both variants.
locator: runs/facts177.tgz
observed_at: 2026-12-22T14:50:02.572357554+00:00
---
Reject the initial dataflow implementation. The input, typed graph, substitutions, adjustments, inferred instructions and ordered reachable graph agree. LRM1 body 267 had 95 locals instead of 93 with the same 125 blocks. BFS index 411 references site 4499 and stores the destination in middle(4500). BFS index 437 must reuse that destination. Parallel allocation incorrectly reserved it again. The resulting object differed by eight bytes, metadata changed and Cargo output checks alone missed it. Preserve this negative sample separately and require exact equality before scoring a corrected schedule.