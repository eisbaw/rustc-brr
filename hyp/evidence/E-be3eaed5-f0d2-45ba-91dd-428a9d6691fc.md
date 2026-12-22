---
id: E-be3eaed5-f0d2-45ba-91dd-428a9d6691fc
title: Parallel traversal, indexing and layout cut warm CUDA time 5.54× with unchanged native outputs
tags: []
data:
- D-ca33d3eb-1d6a-429f-8400-c1baf2d6beea
archived: false
created_at: 2026-12-22T01:59:04.517490249+00:00
updated_at: 2026-12-22T01:59:04.517497222+00:00
kind: evidence
source: gx10:topics/rust_gpu_accel/runs/{lexer-parallel-kooow2s7,audit-parallel-ypzrwz7k}, Nix just lexer-parallel and python3 -Bu runs/parallel-audit94.py runs/lexer-parallel-kooow2s7. Archive includes results, trace tables and checksums, inputs and objects, command logs, sanitizer script. Local PC replay using E-d3614b8a inputs included.
locator: runs/proof94.tgz
observed_at: 2026-12-22T01:59:04.496530862+00:00
---
Three shuffled groups per input, each a cold process and a separate 12-repeat worker process for each schedule and device, core 6. Exclude first reuse sample. Paired median warm CUDA ratios 5.540× original, 5.547× edited. Original medians baseline GPU 3298 µs to 595, CPU 341 to 441. Edited GPU 3300 to 595 and CPU 346 to 444. One-shot GPU 305.67 to 301.66 ms original, 306.36 to 297.35 edited. Host export 57.56 and 58.22 ms. Separate one-shot traces agree on 1,343,532 H2D and 131,608 D2H with no intermediate sync. Kernel sums 5578 to 737 µs, visit 1585 to 75, collect + requests 763 to 163, select 1336 to 32, layout 1446 to 20. Typed lowering still 331 µs. Serial owner loop within request warp, serial final ELF headers. All final objects within a source version matched E-d3614b8a bytes and stock outputs on 40 inputs, nine trap probes per GPU schedule and version, refusals matched for loan, whole unit, missing and stale core. Intermediate repeats not exported. Local CPU replay cross-checked BFS order of 11399, 11399 and 11443 PCs respectively. 4095 packed slots, 64 local calls and 32 loan limit per body. Original image under compute-sanitizer memcheck, synccheck and racecheck zero reported errors or shared hazards, identical object. No generated code change and GPU still slower than either CPU worker.