---
id: H-9fbeaadf-76e1-417f-bc3a-a1ab6a3df155
title: At least 20% of the functions that Cranelift compiles in a rust-analyzer build from nothing are the same, apart from names of symbols, as one compiled earlier in that build.
tags:
- cranelift
- clean
- cache
- memoization
archived: false
created_at: 2026-12-24T10:59:04.827490938+00:00
updated_at: 2026-12-24T10:59:04.827518276+00:00
kind: hypothesis
scope: Complete build of rust-analyzer from nothing, dev profile, all crates that go through Cranelift; key as in cranelift_codegen::incremental_cache, counted over all processes
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
Generic code is instantiated again in every crate and for every type; different types often have the same layout and give the same code. Cranelift has a cache for this (incremental-cache): the key is the function without the names. It would skip optimizing, lowering, register allocation and emission of such a function, about 60% of the backend. Looking up and storing costs time as well.