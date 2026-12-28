---
id: A-09e7965f-d5ca-4e39-a0de-ade17de8d38c
title: 'Assessment: weakened'
tags: []
archived: false
created_at: 2026-12-27T08:07:10.290014762+00:00
updated_at: 2026-12-27T08:07:10.290583462+00:00
kind: assessment
hypothesis: H-feb392c8-6f3b-480a-b5c3-b98c23efba04
judgment: weakened
confidence: 0.85
evidence:
- E-d73f1e31-b370-4cb8-9e20-6fbeda23168d
criterion: null
based_on: 658693257df038ca233fd90302d063e25603348f7edfebc398bd5bfd706160cb
supersedes: []
---
One limit at the start of a compilation is the wrong rule: with about 560 free blocks, ruff gains 17% without huge pages, but rust-analyzer loses 20%. None of the criteria covered that case. What costs is only the time after the last free block is gone; that is H-0f2c1a39.