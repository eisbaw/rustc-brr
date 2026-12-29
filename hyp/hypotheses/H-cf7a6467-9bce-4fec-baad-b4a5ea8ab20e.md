---
id: H-cf7a6467-9bce-4fec-baad-b4a5ea8ab20e
title: If rustc keeps the machine code of each function under a hash of Cranelift's input without names, and uses it for every later function of the same process that is the same, full builds of rust-analyzer and ruff take at least 2% less time
tags:
- clean
- cranelift
- cache
- memoization
archived: false
created_at: 2026-12-29T09:33:44.330733410+00:00
updated_at: 2026-12-29T09:33:44.330804028+00:00
kind: hypothesis
scope: rustc-brr with Cranelift, clean dev builds, gx10 with 20 cores; one table per rustc process, nothing kept between processes
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
H-9fbeaadf: 64% of the functions and 44% of the instructions that Cranelift compiles for rust-analyzer had the same key as an earlier one in the same process, mostly generic code for types with the same layout. Cranelift's own cache serializes the results and hashes with SHA-256; in memory, a 128-bit SipHash and shared results are enough, and cranelift_module can define a function from bytes, so Cranelift stays unchanged. Bound: Context::compile_stencil has 11.6% of the user cycles of a full build of ruff, 7.8% in uv, 10.0% in rust-analyzer (profiles of 2026-12-29). With 44% saved and a tenth lost for hashing, 3 to 4% of the processor time remain. Different from H-55e84b11, where all processes of a build share a cache.