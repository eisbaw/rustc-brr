---
id: E-53de0e13-d22b-4acb-8a4d-e9caa7a964ba
title: Cranelift with unwinding makes rust-analyzer from nothing only 3% faster
tags: []
archived: false
created_at: 2026-12-24T10:59:12.404098439+00:00
updated_at: 2026-12-24T10:59:12.404122244+00:00
kind: evidence
source: results/clif3.jsonl, bench.py, 5 rounds, GX10, 2026-12-24
locator: ''
observed_at: 2026-12-24T10:59:12.233299033+00:00
---
Ratios of the medians from nothing: ripgrep 0.89, rust-analyzer 0.975, ruff 0.61, uv 0.92. In pairs rust-analyzer was slower in 2 of 5 rounds. Processor time fell from 228 to 197 s, but fewer cores were busy (12.9 before, 11.8 after).