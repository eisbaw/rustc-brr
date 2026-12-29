---
id: E-d6c1155d-1a7d-4d5b-8dde-a5af35ecba25
title: 'Part of this was built before: with -Zlink-beside-save, full builds of rust-analyzer took 2.7% less time and those of ruff 3.4% less, uv 0.7% more, but equal setups differed by 2 to 3%'
tags: []
archived: false
created_at: 2026-12-28T10:11:22.222567652+00:00
updated_at: 2026-12-28T10:11:22.222637382+00:00
kind: evidence
source: E-77960711 of H-e3f2928f; candidates/suite/results/beside.jsonl, 6 rounds, GX10, 2026-12-25
locator: ''
observed_at: 2026-12-28T10:11:21.650129587+00:00
---
The flag was removed because edits did not gain enough. The body of this hypothesis also overstates the end: without the self-profile, stack samples show 0.78 of 12.5 s with one thread, not 3 of 31. 0.44 s of it turn query results into bytes. The list of used symbols takes about 0.1 s; the second in the time line was an effect of measuring.