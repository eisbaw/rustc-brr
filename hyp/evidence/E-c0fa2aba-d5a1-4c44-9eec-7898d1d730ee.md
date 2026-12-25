---
id: E-c0fa2aba-d5a1-4c44-9eec-7898d1d730ee
title: A full build of rust-analyzer needs 1.2% more processor time
tags: []
archived: false
created_at: 2026-12-24T23:54:41.408603163+00:00
updated_at: 2026-12-24T23:54:41.408638410+00:00
kind: evidence
source: candidates/cranelift/results/slots.jsonl, GX10, 2026-12-25
locator: ''
observed_at: 2026-12-24T23:54:41.175090242+00:00
---
Medians of 6 rounds in turns: 172.45 s with the patch, 170.47 s without it, more in each of the 6 pairs. The time is the same (+0.1%). ripgrep: +0.7% processor time, +1.4% time. After an edit: -1.1% and +0.4% processor time. The profile that the compiler is built with was made before the patch, so the changed functions have no counts in it; that may be a part of the cost.