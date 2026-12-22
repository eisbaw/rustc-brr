---
id: E-f019ebe8-eaec-424c-928e-cf5b83ada508
title: One CUDA context emits the lexer and complete consuming executable, missing 2x and runtime gates
tags: []
data:
- D-77903d9d-7a4c-4714-828d-ca95ad1ebc06
archived: false
created_at: 2026-12-22T06:47:01.028174818+00:00
updated_at: 2026-12-22T06:47:01.028184739+00:00
kind: evidence
source: GX10 just whole-worker program-worker compiler-program at eea37025, compiler-program-slcz1tnp incl independent -Ztime-passes replays
locator: runs/compiler-program-slcz1tnp-proof.tgz
observed_at: 2026-12-22T06:47:00.993202236+00:00
---
Frozen compiler release -j8, opt3 unwind 16 requested CGUs. Per phase 12 lanes, one warmup plus three paired groups with fresh targets. 96 builds and two separate Nsight runs. CPU prepares source, expands and resolves, also infers typed input. CPU publishes LPB1 with four authored forwarding bodies, encodes metadata and handles dependencies, consumer analysis, monomorphic MIR and system linking. No overlap of dependent units. Same PID, thread and sole CUDA context per trace. Resolved or typed 800564/1344260 bytes H2D, 20/16 kernels, one 131608 byte readback including 61952 byte object. GPU7 72940 byte H2D, six kernels, mapped result with 28034 byte ELF. 6 actual consumer CGUs 44 placements for 42 functions plus six shims, 18 imports. Pristine archive replay 48 placements for 46 functions. Manifest, unwind, relocation, program and library symbol traps, Unicode and forced cleanup witness passed. Wrong session, pin, relative root, stale and absent product failed. Identical request, object, archive, code and binary fingerprints per policy across both schedules and traced execution. Clean GPU including selected startup 530.938/539.388 ms vs stock 394.756. Steady 230.364/246.730 ms vs 361.981 pristine, 398.687 disabled, GPU lexer only 267.522/260.937 and native CPU 225.681/254.321. Paired GPU speedup 1.530/1.428, matched CPU ratios 1.004/0.933, runtime cost 2.384/2.400. Paired deficits 54.185/70.552 ms, warm library worker 7.893/4.968 ms and program worker 0.376/0.375 ms. Separate one-shot identical binaries with time passes show linker 36.59/41.12 ms, type check 7.30/3.94, monomorphization graph walk 12.28/5.21. MIR preparation not isolated. Caches warm, excludes installation and dependency pin, starts through Cargo exit. Record includes trace timelines, proof runs and raw receipts, omits repeated input/object bytes for timed rows and raw Nsight databases.