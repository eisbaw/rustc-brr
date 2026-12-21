---
id: E-cb36935b-aa4f-448f-a6fc-ed6d9f490d1d
title: GX10 whole-crate allocation reduces is_xid_start SP-relative accesses from 104 to 12 and lowers median runtime on all four clients
tags: []
data:
- D-ebf51e5d-2ea6-460b-a934-05c334d9b259
archived: false
created_at: 2026-12-21T07:31:12.624828490+00:00
updated_at: 2026-12-21T07:31:12.624832126+00:00
kind: evidence
source: gx10:~/topics/rust_gpu_accel/runs/whole-regalloc-gjl2rd35, release 52ff6e01b
locator: ''
observed_at: 2026-12-21T07:31:12.618767339+00:00
---
Seed 520023, one excluded warmup and ten trials with shuffled order and paired reversals, 10000 bootstrap resamples. Allocated divided by stack-only execution time in linked Rust loops (lower is better) measured 0.477 [0.476,0.685] for early unicode-ident, 0.361 [0.358,0.366] for early 1026-item table, 0.633 [0.590,0.755] for Adler, 0.643 [0.358,0.645] for state. Each allocated capture was replayed with stack-only selection against the actual stack-control ELF. All outputs verified against pristine and matched LLVM and independent references. In the 256-case pressure fixture, non-inlined calls and backedges with 18 scalars and a two-limb value triggered all five callee-save pairs and actual spill reloads. Changing the native input assignment from x0 to xzr made 255 values differ. All 256 cases reread an escaped local correctly after a mutating call. Nsight traces show one HtoD through lowering (including allocation), layout and native ELF publication. GPU2 also optimizes the uploaded MIR. Identity SHA-256 82b85c024da51e94352b29e7502a99f61decd7a95038df82ec6110a14614866a. Prior screening runs/whole-regalloc-u4jq5lqs showed the same direction before the wide fixture and replay checks were strengthened.