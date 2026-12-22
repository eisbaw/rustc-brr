---
id: E-a7f9d7ea-1f8c-44d0-afe3-de1fdd795dff
title: CUDA reproduced all 76879 region values in the three stock dump sets
tags: []
data:
- D-8fb75ae6-5af4-4cf0-978a-b11928683b1e
archived: false
created_at: 2026-12-22T17:24:07.413253+00:00
updated_at: 2026-12-22T17:24:07.413263838+00:00
kind: evidence
source: GX10 bbb90963 Nix just resident-regions runs/stock-critical-22rxi9ob. Pinned stock 520023de9 and E-26d59ad0. Includes MIR, raw dot graphs, timing logs, complete results and trace rows. Excludes SCC files, binary tools and Nsight databases.
locator: runs/lifetime-f5sqg7a2-proof.tar.zst
observed_at: 2026-12-22T17:24:07.367124013+00:00
---
3702 bodies (73 rustc_lexer, 1294 itertools, 2335 serde_core), 103148 edges, 239283 points and 63 placeholders. All 6428352 bytes of whole output identical to stock solutions on the indexed CPU and both GPU schedules. Both found the missing lifetime relation on the standalone invalid case. Four obligations on three valid nested closures require enclosing scopes. Stock query wall unions typeck_root / mir_borrowck in ms were 15.049/13.802, 273.732/246.642, 340.054/348.495. These intervals include far more than propagation. This is a standalone test after stock liveness and constraint lowering. The three diagnostic compiles took 0.185/1.073/1.710 s, packing plus oracle checks 6.423 s. CUDA initialization and allocation 198–202 ms. No compiler or build speedup established.