---
id: E-3ae597d9-cdad-4ad5-84d1-d63ec8b14bd4
title: 'Improved version: the peak of memory still rises by 77% in uv and 22% in ruff'
tags: []
archived: false
created_at: 2026-12-29T05:03:49.569321897+00:00
updated_at: 2026-12-29T05:03:49.569367885+00:00
kind: evidence
source: gx10, results/build-after.jsonl and after-stat.txt (q150.sh), clean dev builds, 12 alternating rounds, 20 in ripgrep, 2026-12-29 05:08 to 06:02
locator: ''
observed_at: 2026-12-29T05:03:49.262325398+00:00
---
One build each, at most 8 GB: uv 3.58 to 6.34 GB, ruff 4.13 to 5.04, rust-analyzer 4.67 to 6.17, ripgrep 1.51 to 2.04. At most 4 GB: 6.07, 6.21, 6.03, 2.19. At most 2 GB: 4.44 (24%), 5.02 (22%), 5.35 (15%), 2.08. How much of the 8 GB is used depends on how many free blocks of 2 MB the kernel has. 514 compilations with a pool and 29 checks of Cargo's side, none wrong; the tests of the whole version are still to come.