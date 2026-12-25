---
id: E-e150ab72-ebb6-4c4d-915c-2a0db1a7cecf
title: With keys, the median full build of uv takes 2.1% less time and that of rust-analyzer 4.4%
tags: []
archived: false
created_at: 2026-12-25T11:15:26.733538605+00:00
updated_at: 2026-12-25T11:15:26.733575023+00:00
kind: evidence
source: candidates/suite/results/keys.jsonl, GX10 with idle GPU, optimized compiler with and without -Zgeneric-keys, 6 rounds, 2026-12-25
locator: ''
observed_at: 2026-12-25T11:15:26.490808952+00:00
---
uv 28.80 and 28.18 s, rust-analyzer 15.74 and 15.06 s, without and with the flag; processor time -2.1 and -0.4%. Our compiler without the patch: 29.41 and 15.50 s. The 4.4% in rust-analyzer go with hardly less processor time, so they are probably chance. Paused for 87 minutes after 91 of 108 builds, between two builds.