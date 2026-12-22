---
id: E-84ab5ddc-cff3-4d0a-9f0e-b858f1650d3a
title: Four raw crates compiled in one graph but warm CUDA lost to eight CPU workers
tags: []
data:
- D-35fc8d94-4d22-4aad-b668-2a252d6acf60
archived: false
created_at: 2026-12-22T22:46:40.262115898+00:00
updated_at: 2026-12-22T22:46:40.262138730+00:00
kind: evidence
source: GX10 Nix just graph-source, 796f7cd7. Eight pinned cores, six alternating CPU/CUDA groups with 12 warm publications after cold, three separate pristine Cargo controls per width. Nsight and strace in separate runs. Replayed all 64 cases locally on QEMU.
locator: runs/graph-source-7cvati6b-proof.tar.zst
observed_at: 2026-12-22T22:46:40.158641156+00:00
---
Trusted four-unit compiler benchmark only. No Cargo metadata on direct path. Raw module inputs plus the identified source-unicode/slice.tmpl standard-library search specialization, private ABI for 74 lexer bodies, 11 Unicode items and a restricted iterator consumer lowered to a Linux syscall runtime. Original 94848-byte AArch64 ET_EXEC hash 68cf83294d711404d4960eb418782937e26e84f9aa0e0c6b0e554c6bc09fee84 matched CPU and GPU. All eight edits/original cases matched stock across eight argv fixtures. 576 expected source opens in one process, rotated inputs and per-unit rejection with a valid sibling. Per graph one 133508 byte upload and one 115776 byte terminal receipt. 64179880 CUDA scratch bytes per slot plus request/reply buffers, excluding driver overhead. One graph CPU/GPU warm 0.954/1.396 ms, cold through publication 3.684/253.697 ms. Eight graphs 1.170/3.811 ms warm, 4.919/275.388 ms cold. Teardown separately 0.632/116.468 and 2.591/124.599 ms. Stock Cargo through exit 323.434 and 510.269 ms, different semantics. Peak seven simultaneous body kernels, 15 kernels overall. Slowest eight-graph warm trace medians Unicode resolve 571.824 us and lexer sharedBodies 467.872 us. Scaled fixture process median over the eight source variants 1.012 ms GPU output vs 0.470 ms stock. No general Rust, panic, allocator, stdout failure or ABI equivalence claim.