---
id: E-6fdc99d4-c2dc-44dd-b6b2-2ba839d2b54e
title: 'First count passed: a table with 256 places per type would already have 73 to 79% of the types and 78 to 82% of the generic arguments that are looked up'
tags: []
archived: false
created_at: 2026-12-28T10:32:36.406464441+00:00
updated_at: 2026-12-28T10:32:36.406503251+00:00
kind: evidence
source: counting build (branch count-intern), 8 threads, complete compilations with incremental state, x86-64 laptop, 2026-12-28
locator: ''
observed_at: 2026-12-28T10:32:36.128038851+00:00
---
ruff_python_semantic, hir_ty, ruff_linter. Types: 72.7, 78.8, 72.7% with 256 places, 61 to 66% with 64, 79 to 85% with 1024. Generic arguments: 78.7, 82.2, 78.0%. Predicates: 49 to 53%. hir_ty looks up 23 million types and 21 million lists of generic arguments. In the implementation all tables of a thread share 512 places, so the real shares are somewhat lower.