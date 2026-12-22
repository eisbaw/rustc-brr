---
id: TASK-155
title: Link the real Rust consumer and lexer into a runnable PIE on CUDA
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T10:10:00Z'
updated_date: '2026-12-22T10:25:00Z'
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
- [x] #1 Compare with GNU link on the same inputs and with an identical indexed CPU implementation. Independently inspect load permissions, entry, dynamic symbols, relocations and unwind calls. Reject unresolvable imports, out-of-range or malformed records without writing a product. Check success, panic and Drop and prove control reaches both native objects.
- [x] #2 Trace actual device work including copies and profile cold and persistent wall against CPU controls. Report output runtime, executable and dependency sizes. Keep host and device choices explicit. Preserve original package timing rules.
- [x] #3 Host may read and pack input bytes. Require device archive selection, resolution, layout, relocation and final emission. Verify actual loaded paths, provider hashes and the wrong-library control. The separate acquired-input panic probe must emit one cleanup marker.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Use verified object replay inputs from E-a7dc4c69, pinned standard library and GNU as control. GPU handles archive selection, runtime symbol matching, ET_DYN placement, GOT/PLT, relocations and unwind layout. Keep a single result boundary. Compare against identical CPU code and shared GNU runtime.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-50475e8e supports H-c9a36e26 on GX10. Seven CUDA kernels from archives and GPU7 object through AArch64 PIE, one application upload and one terminal copy. Both selected functions hit, actual runtime providers verified, panic and cleanup verified. Six rejection controls per case. Warm paired 17.645x GNU shared but 0.497x matching CPU. 1.552ms GPU, 0.777ms indexed CPU, 28.297ms GNU. Cold GPU 201.728ms to first output, 304.591 through teardown. Serial selection and dynamic emission remain on GPU. TASK-156 needed to measure any Cargo benefit. Pilot cold excluded after timeout polling review.
<!-- SECTION:FINAL_SUMMARY:END -->
