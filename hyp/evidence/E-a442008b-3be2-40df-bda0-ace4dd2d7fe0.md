---
id: E-a442008b-3be2-40df-bda0-ace4dd2d7fe0
title: ruff does not get slower when scripts get their slots at once
tags: []
archived: false
created_at: 2026-12-28T21:42:31.479319045+00:00
updated_at: 2026-12-28T21:42:31.479366336+00:00
kind: evidence
source: gx10, results/build-now.jsonl, 2026-12-28
locator: ''
observed_at: 2026-12-28T21:42:31.169554902+00:00
---
8 alternating rounds, clean: only aws-lc-sys (not in ruff, so this is a control) 0.972 (0.876 to 1.069), also jemalloc and zstd 0.981, with nice 0.955. The control shows how far medians of ruff scatter: 3%. rust-analyzer and ripgrep are still to be measured.