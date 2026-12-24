---
id: H-a2c68efa-c38f-49b6-bfa1-49f53be98cef
title: Compiling our rustc for the processor it runs on (-Ctarget-cpu for Armv9 with direct atomic instructions, instead of baseline Armv8 with atomics behind a function call) makes clean dev builds with 8 frontend threads at least 3% faster.
tags:
- pgo
- build
archived: false
created_at: 2026-12-23T22:38:08.218789403+00:00
updated_at: 2026-12-23T22:38:08.218799667+00:00
kind: hypothesis
scope: GX10 (Cortex-X925 and A725), our compiler with the official build settings, with and without RUSTFLAGS_NOT_BOOTSTRAP=-Ctarget-cpu=cortex-a725; same LLVM; tuned settings; medians of 3 rounds
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
The target uses +outline-atomics: every atomic operation calls a helper that checks the processor. The parallel frontend uses atomics in every Arc, lock and query lookup. A compiler that is built on the machine where it runs does not need that. LLVM itself stays as downloaded.