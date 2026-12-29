---
id: E-bcaac02a-a25d-4931-aff3-afd1bce064ed
title: Steps that suit a GPU are 49% of a link in uv, 46% in ruff and 52% in rust-analyzer, and mold already uses 14 to 16 of 20 cores
tags: []
archived: false
created_at: 2026-12-28T20:22:17.432939862+00:00
updated_at: 2026-12-28T20:22:17.433148675+00:00
kind: evidence
source: gx10, rustbench/results/q126.log, mold --perf at the end of linkonly.py, 2026-12-28, one link for each project
locator: ''
observed_at: 2026-12-28T20:22:16.857568583+00:00
---
Wall time of the step divided by the median time of the whole link (0.211, 0.143, 0.155 s). Resolving symbols 39, 18, 30 ms; merging strings 11, 11, 6; scanning and applying relocations with the copy 42, 27, 34; build ID 11, 10, 11. Removing unused sections, a graph search, would add 29, 24, 18 ms. The version with -Zlink-all-sections and a random build ID already goes without these last two. The copy step also contains the page faults of the new file, which stay with the CPU. Processor time of a link: 2.95, 1.75, 2.15 s. The criterion asks for medians of 20 links; this is one each, and the values are right at the limit. Even if these steps took no time at all, uv would save about 0.1 s of the 0.41 s of an edit in the program itself, and below 0.5% of a full build.