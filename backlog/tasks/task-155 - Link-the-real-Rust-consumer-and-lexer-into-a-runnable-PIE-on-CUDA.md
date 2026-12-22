---
id: TASK-155
title: Link the real Rust consumer and lexer into a runnable PIE on CUDA
status: To Do
assignee: []
created_date: '2026-12-22T10:10:00Z'
updated_date: '2026-12-22T10:11:00Z'
labels:
  - research
  - wave17
  - native
  - linker
  - parallel
dependencies:
  - TASK-154
priority: high
ordinal: 158000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/program-link. Port the entire final link of the supported original package on the GPU. Parse the actual AArch64 objects, select archive definitions, resolve symbols, plan load segments, apply relocations, generate dynamic loader and unwind records, and emit the final file in one resident pipeline. Use stock toolchain libraries, preserve unwinding and show host work. Match the runtime selected in TASK-154.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compare with GNU link on the same inputs and with an identical indexed CPU implementation. Independently inspect load permissions, entry, dynamic symbols, relocations and unwind calls. Reject unresolvable imports, out-of-range or malformed records without writing a product. Check success, panic and Drop and prove control reaches both native objects.
- [ ] #2 Trace actual device work including copies and profile cold and persistent wall against CPU controls. Report output runtime, executable and dependency sizes. Keep host and device choices explicit. Preserve original package timing rules.
- [ ] #3 Host may read and pack input bytes. Require device archive selection, resolution, layout, relocation and final emission. Verify actual loaded paths, provider hashes and the wrong-library control. The separate acquired-input panic probe must emit one cleanup marker.
<!-- AC:END -->
