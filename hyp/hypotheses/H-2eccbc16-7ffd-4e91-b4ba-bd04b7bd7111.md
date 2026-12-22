---
id: H-2eccbc16-7ffd-4e91-b4ba-bd04b7bd7111
title: One typed native submission can implement all lexer escapes and shebang handling
tags: []
archived: false
created_at: 2026-12-22T04:10:32.939405336+00:00
updated_at: 2026-12-22T04:10:32.939411076+00:00
kind: hypothesis
scope: TASK-111 Pinned GX10 lexer 0.1.0, all 23 remaining handwritten bodies using private callback ABI
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
Native lowering can implement the byte and Unicode escape graphs including mutable captures, raw ranges and shebang handling with only a final terminal transfer. Exercise two separate callback types and a source edit against independent stock code.