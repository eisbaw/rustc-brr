---
id: E-9bbe1222-9029-4bae-8acd-22e8bfc09fae
title: Processor time of full builds falls by 2.7% in rust-analyzer and by 1.54% in ruff with a pool of 32 instead of 4
tags: []
archived: false
created_at: 2026-12-28T23:39:34.769135184+00:00
updated_at: 2026-12-28T23:39:34.769175053+00:00
kind: evidence
source: gx10, bench.py, series build-night.jsonl (q143.sh), clean dev builds, 8 alternating rounds in rust-analyzer, uv and ruff, 16 in ripgrep, 2026-12-28 23:20 to 2026-12-29 00:27
locator: ''
observed_at: 2026-12-28T23:39:34.468013895+00:00
---
Medians of the ratios within rounds, night (32) to night-pool4 (4), processor time: rust-analyzer 0.973 (0.967 to 0.988, less in 8 of 8), ruff 0.9846 (0.981 to 0.995, 8 of 8), uv 0.996 (7 of 8), ripgrep 1.002 (7 of 16). ruff passes the limit of 1.5% only just. Wall-clock time shows no gain: rust-analyzer 1.014, ruff 0.989, uv 1.002, ripgrep 1.019, with single ratios between 0.82 and 1.14.