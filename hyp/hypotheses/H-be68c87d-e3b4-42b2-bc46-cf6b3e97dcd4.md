---
id: H-be68c87d-e3b4-42b2-bc46-cf6b3e97dcd4
title: If rustc returns all of Cargo's job slots when it ends, full builds take at least 1% less time
tags:
- jobserver
- full-build
- parallel
archived: false
created_at: 2026-12-26T15:41:55.653001919+00:00
updated_at: 2026-12-26T15:41:55.653081271+00:00
kind: hypothesis
scope: Full dev builds of ruff, rust-analyzer, uv and ripgrep on GX10 with rustc-brr
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
With several frontend threads, a rustc that ends sometimes keeps a slot that it has just received: a thread asked for it and got one from another thread first. The slot is then missing for the rest of the build. In small test crates this happens in 1% to 2% of runs of the unpatched compiler, and up to 12% with -Zfast-exit. In full builds, 1 to 3 of 19 slots were gone at the end, with the official nightly with 8 threads (tuned) and with rustc-brr. The fix returns them before the process ends.