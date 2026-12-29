---
id: E-bf8c0fc5-2a4c-4f0b-b0ab-ea21a79f0645
title: 'Repeated with 30 rounds: rust-analyzer 0.996, so 1.033 in 10 rounds was chance'
tags: []
archived: false
created_at: 2026-12-29T02:49:43.262320451+00:00
updated_at: 2026-12-29T02:49:43.262360431+00:00
kind: evidence
source: gx10, results/build-long2.jsonl (q148.sh), 30 alternating rounds, clean, 2026-12-29 03:12 to 03:44
locator: ''
observed_at: 2026-12-29T02:49:42.898524589+00:00
---
Slots at once only for scripts that take a second: 0.996 (0.853 to 1.135, faster in 17 of 30) compared with the Cargo before, 0.991 compared with an identical copy of that, which itself is at 0.986. Processor time 1.002. With ripgrep 0.993 (40 rounds) and ruff 0.970 (10 rounds, copy 0.962), no project is slower.