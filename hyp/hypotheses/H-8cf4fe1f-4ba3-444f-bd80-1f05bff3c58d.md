---
id: H-8cf4fe1f-4ba3-444f-bd80-1f05bff3c58d
title: Register-based cursor leaves and vector aggregate moves reduce scaled program latency by at least 20%
tags: []
archived: false
created_at: 2026-12-22T22:55:12.552222418+00:00
updated_at: 2026-12-22T22:55:12.552238304+00:00
kind: hypothesis
scope: TASK-188 Freestanding original four-crate benchmark on GX10. Compare the E-84ab5ddc direct path, E-4c7817c5 programs and the new native output on core 6.
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
Compile all four sources in the same graph with AArch64 leaf register selection, wide value moves, direct branches and register-resident caller state. Check original, all edits and stock output parity separately from warm compile time. Compare 10 balanced groups of five scaled executions excluding one warmup group, alongside stock release and prior projected GPU program. This is a relative progress test, distinct from the 5% PRD gate.