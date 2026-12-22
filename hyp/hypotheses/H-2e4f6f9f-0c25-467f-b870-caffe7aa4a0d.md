---
id: H-2e4f6f9f-0c25-467f-b870-caffe7aa4a0d
title: Parallel constraints and MIR construction within lexer owners reduce time through Cargo
tags: []
archived: false
created_at: 2026-12-22T14:40:59.821160368+00:00
updated_at: 2026-12-22T14:40:59.821168234+00:00
kind: hypothesis
scope: TASK-177 GX10 frozen compiler package. Compare GPU_LEXER_DATAFLOW with independent streams using the same Rust frontend, work inputs, outputs, placement and allocator.
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
Use multiple lanes per owner for type and IR dependencies, retaining device scratch. Expect lower median warm lexer service union and through-Cargo time at both one and eight targets than the per-slot serial-owner implementation. Compare with matched CPU and stock separately. Exclude fault and diagnostic runs.