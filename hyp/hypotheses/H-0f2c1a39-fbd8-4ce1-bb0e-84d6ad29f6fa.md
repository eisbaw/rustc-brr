---
id: H-0f2c1a39-fbd8-4ce1-bb0e-84d6ad29f6fa
title: rustc uses huge pages until the kernel has none left, and is then as fast on fragmented memory as after a restart
tags:
- incremental
- memory
archived: false
created_at: 2026-12-27T08:06:39.848498607+00:00
updated_at: 2026-12-27T08:06:39.848569570+00:00
kind: hypothesis
scope: rustc-brr on GX10, edits and full builds, ruff, rust-analyzer, uv, ripgrep
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
Recorded every 10 ms during an edit in ruff (published version, 399 free blocks of 2 MB in the zone Normal): for 1.2 s rustc gets 489 huge pages without a stall. Then the zone has 0 free blocks, and until the end the kernel tries about 1860 times to make one by moving memory, 99.7% in vain. The zone DMA still has 218 free blocks, which ordinary programs do not get, so only Normal counts.

Idea: a thread in rustc looks at /proc/buddyinfo every 10 ms and calls prctl(PR_SET_THP_DISABLE) when fewer than 64 blocks are left. What is in huge pages stays there, everything after that gets small ones, and nobody stalls. If that is cheap enough, full builds could use huge pages in this way, too, which made them slower before.

Emulated with LD_PRELOAD (thpstop.c) before anything is built. Seen before this was filed: 5 builds of ruff, 2.03 to 2.7 s instead of 2.7 to 3.0 s, no stalls.