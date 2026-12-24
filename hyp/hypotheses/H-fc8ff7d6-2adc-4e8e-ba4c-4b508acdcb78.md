---
id: H-fc8ff7d6-2adc-4e8e-ba4c-4b508acdcb78
title: Putting the machine code of rustc and LLVM on 2 MB pages, shared by all processes, makes the check of rust-analyzer and its body edit at least 3% faster.
tags:
- memory
- tlb
- environment
archived: false
created_at: 2026-12-24T00:57:15.883251913+00:00
updated_at: 2026-12-24T00:57:15.883270192+00:00
kind: hypothesis
scope: GX10 with idle memory, our optimized compiler with all features, tuned settings; the text of librustc_driver and libLLVM mapped from a shared-memory copy with huge pages (preloaded library) against the plain files; medians of 3 rounds
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
The compiler is bound by memory latency: when the GPU doubles the latency from 123 to about 230 ns, one rustc takes 1.47 times as long. The heap is on huge pages already, the code is not: librustc_driver has 58 MB of code and this kernel does not put files on huge pages. Compilers have large instruction footprints and miss in the instruction TLB often.