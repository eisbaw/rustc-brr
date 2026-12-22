---
id: E-e75b15ce-a6ce-48fe-a7ab-065682d53edd
title: Three untyped Rust graphs in one CUDA batch beat eight CPU threads by 1.08× for partial warm type propagation
tags: []
data:
- D-48fe8c01-f8fd-4501-a8f7-021a4850efeb
archived: false
created_at: 2026-12-22T16:51:57.682446616+00:00
updated_at: 2026-12-22T16:51:57.682456423+00:00
kind: evidence
source: GX10 6aa14270 Nix just resident-generics runs/stock-critical-22rxi9ob. Pinned stock 520023de9, guarded fork 7cd57601a. Includes four HIR inputs, pristine type oracle, all terminal vectors, timing logs and separate Nsight capture. Excludes worker and oracle binaries.
locator: runs/resident-generics-zflf30g3.tar.zst
observed_at: 2026-12-22T16:51:57.635705959+00:00
---
All 3915 bodies supplied. Pristine stock matched 769/2190 lexer, 5286/23848 itertools, 11210/38718 serde_core expression shapes. Total 17265/64756 with zero disagreements and 47491 unresolved. Includes 3203 parameter and 3581 reference shapes, which overlap. Tuple arity and ADT identity omit element types and substitutions. All modes flagged the same invalid primitive assignment as stock E0308. Three rotated process groups, one warmup plus 16 samples each. Median of medians 871.649 us CUDA including transfers, 1134.119 us same schedule CPU and 939.464 us early convergence CPU, eight pinned CPUs. Separate 17-batch Nsight run observed one 28880472-byte upload, 19 kernels with three crate rows, one 1095788-byte download per batch. Medians after warmup 470.800 us upload, 327.872 us kernels, 22.464 us download. Excludes file input and host projection processes (28.943, 137.723, 242.648 ms) and GPU setup 195.893 ms from warm numbers. No full type checking, trait solving, borrow checking, output program or build speedup established.