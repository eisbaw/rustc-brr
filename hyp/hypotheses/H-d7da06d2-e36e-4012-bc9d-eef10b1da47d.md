---
id: H-d7da06d2-e36e-4012-bc9d-eef10b1da47d
title: Our compiler with mimalloc instead of jemalloc needs at least 2% less processor time for full builds.
tags:
- compiler-build
- allocator
archived: false
created_at: 2026-12-24T19:54:45.639006184+00:00
updated_at: 2026-12-24T19:54:46.562505780+00:00
kind: hypothesis
scope: GX10 with idle GPU, no huge pages; our compiler with Cranelift and all features (ours+all+best+complete+single+clif+path); variants differ only in how the compiler is built (candidates/compiler-build/variants.nix), and all give the same standard library; at least 4 rounds of full builds, setups taking turns; processor time as median over rounds
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
In first-build (H-95a3a19a), mimalloc was 2% faster than jemalloc with a rustc from Nix in ripgrep, on huge pages. With 8 frontend threads and up to 20 processes, the sharing between threads matters more. mimalloc is linked in the place of jemalloc.