---
id: H-75cea7de-2fef-4fdb-ba79-d02aed708af5
title: Fusing QIN4 with the graph Unicode library preserves the projected specialization and usage gaps
tags: []
archived: false
created_at: 2026-12-22T23:39:08.406096666+00:00
updated_at: 2026-12-22T23:39:08.406104561+00:00
kind: hypothesis
scope: TASK-187 Stock reader audit of E-48252cca fused products against the prior E-f1d89643 projection, original and edited source, matched stock, GPU and CPU archives.
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
Read the actual archived outputs with the pinned stock driver. Compare both metadata formats, CTFE, allocation ownership and exact added specialization keys and caller edges for the two original clients. Check measured hashes first. The earlier unfused export has 13 usage differences and 14 plus 17 surplus keys.