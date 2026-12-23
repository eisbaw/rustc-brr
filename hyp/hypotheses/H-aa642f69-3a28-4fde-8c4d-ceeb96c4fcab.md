---
id: H-aa642f69-3a28-4fde-8c4d-ceeb96c4fcab
title: A code generator that works in one pass instead of LLVM makes a first dev build at least 0.3 s faster.
tags:
- first-build
- backend
archived: false
created_at: 2026-12-23T17:57:03.069069892+00:00
updated_at: 2026-12-23T17:57:03.069079876+00:00
kind: hypothesis
scope: GX10, ten fast cores, rustc 1.99.1, first clean dev build of ripgrep through Cargo with an empty store
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
Compared with the official rustc 1.99.1, mold, huge pages, 8 frontend threads, no incremental cache and line tables only: 2.21 s (settings.py summary). TPDE (arxiv.org/abs/2505.22610) reports 8 to 24 times faster code generation than LLVM without optimization, also on AArch64. Cranelift for rustc exists, but not for the stable aarch64 release 1.99.1. Risks: debug information, inline assembly, SIMD, and unwinding.