---
id: TASK-013
title: Support native Cargo dependency outputs and invalidation on the GPU path
status: To Do
assignee: []
created_date: '2026-12-20T19:10:00Z'
updated_date: '2026-12-20T19:35:00Z'
labels:
  - resident-mir
  - cargo
  - coverage
dependencies:
  - TASK-007
priority: high
ordinal: 13000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
TASK-007 probed all 32 Cargo compile units. Cargo requests normal linked and metadata outputs and the bounded single-export object path rejected every unit. The hybrid CLI uses a separate GPU kernel crate and CPU Cargo build script. Enable native Cargo use from rustc and expand from supported free functions. Track remaining language, symbol and dependency blockers separately.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 An ordinary Cargo build consumes a GPU-generated dependency with correct metadata and symbol identity. Test dependent invalidation on a public edit and deterministic unsupported diagnostics.
- [ ] #2 Expand the fixed suite probe to identify the first successful GPU unit and report all CPU-only work. Keep the unmodified corpus, byte capture, and negative controls.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
GPU2 at 14ce6683c introduces multiple exported roots ordered before helpers, symbol names fixed to 31 ASCII bytes and the unmangled fn(u64,u64)->u64 C signature. Native Cargo needs bounded variable-length mangled symbols from rustc and ABI generalization. Keep ELF helper-local symbol ordering and offset scans intact. Test one edited export with its neighbors unchanged.
<!-- SECTION:NOTES:END -->
