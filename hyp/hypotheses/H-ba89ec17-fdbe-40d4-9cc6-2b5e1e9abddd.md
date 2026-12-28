---
id: H-ba89ec17-fdbe-40d4-9cc6-2b5e1e9abddd
title: If each thread first looks into a small table of its own with the types it has interned last, full builds of ruff and rust-analyzer need at least 1.5% less processor time
tags:
- clean
- data-structures
- interner
- cachegrind
archived: false
created_at: 2026-12-28T08:54:44.760667462+00:00
updated_at: 2026-12-28T08:54:44.760780338+00:00
kind: hypothesis
scope: rustc-brr on GX10, scenario clean
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
Interning takes 7.8% of rustc's time in ruff. Most of it waits for one slot of a large table. A direct-mapped table of 2^12 entries per thread stays in the first two caches. First count how often it would have the answer: below 60% it cannot pay.