---
id: E-94a62fdf-04a0-4fcb-ba01-dddea428a1f8
title: Device inference from resolved declarations reproduces the nine native definitions including method and capture edits
tags: []
data:
- D-2e943039-c8e4-43ea-9fc7-d2b0192e90a0
archived: false
created_at: 2026-12-22T02:32:25.714031104+00:00
updated_at: 2026-12-22T02:32:25.714037665+00:00
kind: evidence
source: GX10 stage1 pair 20a847990, nix-shell --run 'just lexer-infer'. Full THIR, binary and trace retained at runs/lexer-infer-lzhjkskr on GX10. Sanitizer replay included.
locator: runs/lexer-infer-lzhjkskr.tgz
observed_at: 2026-12-22T02:32:25.689777828+00:00
---
QIN4 guards reject local typeck, THIR, MIR, loans, mono and typed image. External signature reader on empty crate checks pinned generic schemas and trait implementations. Fresh projection to one CUDA region and execution before typed control. Of 74 bodies 10 lower without error, 9 emitted. Four valid CPU/GPU objects identical to typed, 40 results agree per variant, 9 executed traps per CUDA build. All 347 Expr and 109 patterns, 43 nonempty argument lists, 36 selected targets, 56 adjustments, 50 bindings, 3 captures and 1871 selected LIR ops agree on original. 329 THIR scopes with 18 constructor functions elided, 62 calls. Changed target 526 from 37 to 38, capture edit 3→2, 343 expr and 1856 LIR ops. Missing Iterator::next, hidden local, E0599 4086..4094, E0308 3721..3725, E0499 1035..1045 rejected. All roots refused at EOF_CHAR owner 9 (CUDA worker 301.51 ms, CPU 3.14). Original canonical input 800420 bytes, 14 kernels 2325.792 µs, one D2H 131608. Separate diagnostics only after publication. Three clean sanitizer checks. One lane per independent inference owner dominates trace at 1291.968 µs. Warm resolved CPU/GPU 241/1741 µs, typed default 451/595 with wider lowering. Three post-warmup medians compiler launch through object, original fast typed CPU/GPU 54.52/348.70 ms, resolved 34.04/335.45. Edit 55.20/349.64 and 34.05/333.51. Executable runtime 8.78 vs stock 0.965 ms. Covers restricted type domain and private ABI only. Time saved by skipping general host checks is not a GPU advantage.