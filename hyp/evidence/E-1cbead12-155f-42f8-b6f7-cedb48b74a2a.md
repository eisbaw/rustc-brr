---
id: E-1cbead12-155f-42f8-b6f7-cedb48b74a2a
title: Register-based cursor leaves and vector token moves cut scaled runtime by 38%, still 5.07× stock time
tags: []
data:
- D-5a5d6eab-0444-4ade-8cfe-769832c68073
archived: false
created_at: 2026-12-22T23:00:46.207668831+00:00
updated_at: 2026-12-22T23:00:46.207693381+00:00
kind: evidence
source: GX10 Nix just lexer-runtime, 5a8c8a89. Core 6, 10 balanced groups after warmup, five runs per group, blocking waits. Local QEMU and paired medians independently verified.
locator: runs/lexer-runtime-tenqkpa8-proof.tar.zst
observed_at: 2026-12-22T23:00:46.115819721+00:00
---
Blocking waits supersede E-fa8e51ed process timings. Stock / prior projected / direct / registers scaled elapsed 0.599 / 4.823 / 4.909 / 3.044 ms. Paired new/direct 0.6203 [0.6183,0.6222], new/stock 5.069 [5.023,5.140], Unicode 3.717 [3.665,3.766], mixed 1.068 [1.050,1.078]. Startup and frozen ratios 0.265 and 0.322 reflect a freestanding process. Stock .text 231956 B, file 541968. Prior RX segment 131072, file 144456, no .text. Direct lexer text 57096 to 50756 B, both fixed-layout 94848 B files. Private ABI and syscall caller, no Rust allocator or panic parity. Original and seven edits matched stock on 64 cases and CPU/CUDA products agreed, concurrent invalid requests isolated. Warm CPU/GPU to publication 0.952/1.396 ms single, 1.166/3.896 ms eight. Cold 3.523/249.758 and 4.877/273.438 ms. Stock Cargo separately 324.977 and 510.031 ms. Peak seven body kernels overlapped. Compiler GPU lost to matched CPU at both widths. No PRD recommendation.