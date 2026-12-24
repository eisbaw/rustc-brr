---
id: E-ff79e57c-9ed6-48cb-b7c0-6bc49b522bfb
title: Reusing derives makes the body edit 1.11 times as fast in the median of ratios (0.92, 1.13, 1.08, 1.18), 1.07 times by medians.
tags: []
data:
- D-745bc6db-2855-40b2-bbef-9eaa02834f3b
archived: false
created_at: 2026-12-24T02:43:32.789457825+00:00
updated_at: 2026-12-24T02:43:32.789473061+00:00
kind: evidence
source: bench.py, 4 rounds, GPU busy
locator: ''
observed_at: 2026-12-24T02:43:32.692525271+00:00
---
3.54 to 3.32 s. The scope asks for 5 rounds and idle memory. All setups were measured with a busy GPU, which slows down memory for everybody.