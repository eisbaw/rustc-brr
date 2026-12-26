---
id: E-6b11bebe-c0e4-44df-a6f8-caa985df746b
title: Taking turns saves 56 percent in uv and 33 percent in ruff, but ruff stays 21 percent slower than with tuned
tags: []
archived: false
created_at: 2026-12-26T07:03:14.996520108+00:00
updated_at: 2026-12-26T07:03:14.996564271+00:00
kind: evidence
source: candidates/suite/results/linkers-turns.jsonl
locator: ''
observed_at: 2026-12-26T07:03:14.739300528+00:00
---
GX10, idle GPU, cargo test --no-run --workspace after an edit inside a line, medians of 6 rounds. uv: rustc-brr 12.23 s, with MOLD_JOBS=1 5.39 s, tuned 7.25 s. ruff: rustc-brr 10.56 s, with MOLD_JOBS=1 7.07 s, tuned 5.82 s. Taking turns and no huge pages for rustc either: uv 4.32 s, ruff 5.86 s. Processor time, now with mold: uv 137 s instead of 49 s, ruff 99 s instead of 49 s, so most of the work with many linkers at once is the kernel looking for memory. tuned gains nothing from taking turns: 6.87 s and 5.93 s in linkers-pages.jsonl.