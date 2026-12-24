---
id: E-0d09fd8b-1429-4db1-aa27-c3dd2c9cd6bf
title: Without waiting for the C libraries, uv took 28.4 s instead of 26.8 s, and ruff 17.2 s instead of 16.2 s
tags: []
archived: false
created_at: 2026-12-24T16:14:01.755433200+00:00
updated_at: 2026-12-24T16:14:01.755490941+00:00
kind: evidence
source: candidates/critical-path/no_wait.py, candidates/suite/results/no-wait.jsonl, GX10, 2026-12-24
locator: ''
observed_at: 2026-12-24T16:14:01.527556843+00:00
---
Medians of 5 rounds, taking turns, GPU idle, without huge pages. The single times of uv: 28.5, 28.4, 24.1, 32.1, 24.4 s against 26.7, 26.8, 27.2, 26.8, 26.4 s. The processor time stayed the same (about 390 and 245 s). In ruff, other large crates end at 15.4 of 16 s anyway. The emulation has two Cargos that do not know the priorities of each other, which costs something, so a small gain is not excluded.