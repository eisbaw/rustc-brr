---
id: H-1f9c261c-c18c-4e12-bdf6-dc4c4ad45fcd
title: Bounded owner storage shortens eight simultaneous GPU compiler builds
tags: []
archived: false
created_at: 2026-12-22T23:54:23.902369134+00:00
updated_at: 2026-12-22T23:54:23.902375305+00:00
kind: hypothesis
scope: TASK-195 Replace per-token Body records in graph-mapped with an indexed pool of MaxBodies records, keeping the declaration prefix scan and full zero initialization. Measure on GX10.
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
The 10.78 MB lexer arena is mostly a sparse temporary. Reserve only successful discoveries with a bounded atomic index. Keep output order independent of the reservation order. Compare six alternating GPU pairs of twelve warm groups per width. Use the same raw source inputs and control gates as E-5dee7f37.