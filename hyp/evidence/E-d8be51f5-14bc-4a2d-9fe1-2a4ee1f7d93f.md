---
id: E-d8be51f5-14bc-4a2d-9fe1-2a4ee1f7d93f
title: 'Emulation for ruff on the laptop: after three rounds of removing who asks for all items, a build after an edit still translates all 33,912 to HIR, now for effective_visibilities alone'
tags: []
archived: false
created_at: 2026-12-26T23:51:44.401398077+00:00
updated_at: 2026-12-26T23:51:44.401448405+00:00
kind: evidence
source: candidates/suite/lowering-on-demand/result.txt
locator: ''
observed_at: 2026-12-26T23:51:44.080767641+00:00
---
Medians: 0.6% slower, 0.1% faster and 6.3% faster (10 of 14 rounds) in three versions. The number of translated items never fell, and the processor time by 1 to 3% at most, so the last value does not show what the idea could bring. Each query that is changed so that it no longer asks for all items reveals the next one that does. The metadata has other definition numbers than without the emulation. rust-analyzer was not measured, because the emulation never reached its aim.