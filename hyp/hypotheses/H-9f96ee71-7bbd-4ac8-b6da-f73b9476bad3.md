---
id: H-9f96ee71-7bbd-4ac8-b6da-f73b9476bad3
title: Full builds without the state for incremental compilation are at least 8% faster in two of rust-analyzer, ruff and uv, and the first edit after one is then at most 25% slower in all three, as our wrapper compiles few crates again.
tags:
- clean
- incremental
- disk
archived: false
created_at: 2026-12-24T18:28:18.352388942+00:00
updated_at: 2026-12-24T18:28:40.325165937+00:00
kind: hypothesis
scope: GX10, our compiler with Cranelift and complete units, dev profile; without the state, rustc makes 16 codegen units of a crate instead of 256
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
In full builds, every crate of the workspace is compiled with dependency tracking, and writes its dep graph, query cache and object files for later: 848 MB of dep graphs and query caches in ruff, 1355 MB in uv, 1186 MB in rust-analyzer (E-6de22c67). Later, only the crates that are compiled again need that. A build could leave it out, and a crate would get it when it is compiled for the second time. First the upper bound: CARGO_INCREMENTAL=0 for the full build and for the first edit after it. In a real implementation, the first edit also has to write the state.