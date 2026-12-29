---
id: E-ef321bb8-97ed-4e2e-8cac-7a099c2fb63e
title: The limit of 8 slots makes full builds of uv 6.5% faster again, in a second series
tags: []
archived: false
created_at: 2026-12-28T19:17:11.340277311+00:00
updated_at: 2026-12-28T19:17:11.340336536+00:00
kind: evidence
source: candidates/suite/results/build-rlib.jsonl, gx10, 2026-12-28, 8 alternating rounds
locator: ''
observed_at: 2026-12-28T19:17:11.018226268+00:00
---
uv: time 0.935 (0.804 to 1.043, faster in 7 of 8), processor time 1.012, with the same compiler but for the C libraries of outside crates, which do not matter in uv (1.012 without the limit). In the first series 0.937 (7 of 8). ruff: 0.972 with the limit and 0.961 without.