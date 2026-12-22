---
id: H-67ac23da-a3d3-4aae-924d-e3cfc85ce147
title: Typed native lowering can cover all generated lexer traits alongside the iterator
tags: []
archived: false
created_at: 2026-12-22T04:00:56.701435029+00:00
updated_at: 2026-12-22T04:00:56.701440025+00:00
kind: hypothesis
scope: TASK-110 GX10 QIN5 unmodified rustc_lexer plus edited Mode, trusted pinned compiler, private ABI
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
The generated method graph can be specialized on device from actual HIR, type and method identities while keeping the iterator and trait selector in one submission. Check formatting with both styles, cloning, equality and lexicographic comparisons against stock. Measure the complete worker wall separately from typed preparation and linked execution.