---
id: TASK-062
title: JIT compile the pinned rustc WebAssembly module into native GX10 code
status: To Do
assignee: []
created_date: '2026-12-21T19:22:00Z'
labels:
  - wave4
  - rustc
  - gpu
  - jit
  - research
dependencies:
  - TASK-060
priority: high
ordinal: 65000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/native-rustc-jit to replace interpreter dispatch for the complete rustc_driver_impl guest. The user has ended interpreter work. No interpreter runs, callbacks, hidden CPU compilation of Rust inputs or runtime opcode dispatch. A host-side CUDA JIT at service start may read validated Wasm to generate PTX and assemble/link for GX10. Cache compiled compiler images with their identities across user builds. No application result cache. Keep Rust source, queries and MIR-to-GPU7 handoff on device. Retain the checked index space for recursion and indirect calls. Work on the actual compiler even if too large for a single image. Measure link and loader limits early, with concrete failure evidence.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 JIT real Wasm to executable GPU machine code. Prove native control flow, checked memories, direct/indirect calls and isolated failure via native code inspection, independent validation and changed inputs. Exclude the interpreter and any per-op callbacks from the runtime. Reject stale or corrupt compiler code.
- [ ] #2 Cover the complete pinned rustc guest using independently counted functions, imports, tables and code. Execute real metadata compilation plus a dependent program through GPU7 with pristine CPU import and native comparison. Check erroneous source and a changed program. No host handoff between compiler phases.
- [ ] #3 On GX10 separate JIT generation and load cost from subsequent native compiler launches, record size and memory and contrast the direct CPU timing and historical evidence. Preserve negative results and hard limits in Hyp. For a genuine link or load blocker retain the executable repro and file the measured prerequisites with the native port still open.
<!-- AC:END -->
