---
id: E-82a4c991-bbd7-4ac6-96bc-05bdb34a6cba
title: Headstart reports 20 percent less time for a build of ripgrep 14.1.1 with 8 frontend threads, and 12 to 25 percent less with one
tags: []
archived: false
created_at: 2026-12-23T17:57:38.236640110+00:00
updated_at: 2026-12-23T17:57:38.236652821+00:00
kind: evidence
source: https://github.com/PowderworksCode/headstart/blob/main/docs/results.md
locator: README and results, read 2026-12-23
observed_at: 2026-12-23T17:57:38.169468470+00:00
---
Published by its author, not repeated here. With 8 threads 8.83 s became 7.10 s. With one thread: 7.76 to 5.85 s on 6 cores with an optimized compiler, and 12 to 13 percent in the benchmark suite. Checks: 21 to 37 percent. Building its compiler takes about an hour on 16 cores and 25 GB.