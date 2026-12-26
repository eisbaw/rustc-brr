---
id: H-bb5841c6-3bbe-4c0e-8e9e-95df75b55bfb
title: Lowering to HIR on all frontend threads, with definitions still numbered in the order of the source and with tables for symbols and spans that need no lock to read, makes an edit inside a function at least 6% faster in ruff and at least 5% in rust-analyzer
tags:
- frontend
- parallel
- edit-loop
- first-build
archived: false
created_at: 2026-12-26T14:02:01.144663163+00:00
updated_at: 2026-12-26T14:02:01.144794585+00:00
kind: hypothesis
scope: GX10, idle GPU, setup rustc-brr, scenario body; medians of at least 6 rounds in turns
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
After an edit, 0.32 of 2.14 s in ruff_linter pass between name resolution and the first check of types with only one busy thread (phases.py with a minimum of 4 ms: a gap from 0.79 to 1.11 s). In stack samples, 20 of 22 samples there are in lower_to_hir, called for one item after the other by hir_crate_items, and 8 of them hash the result.

H-dbb78ff2 tried the same in rust-analyzer: slower, and the crate hash depended on the timing. What is different: (1) then, all threads shared one lock for all symbols and one for all spans that do not fit into 8 bytes. A span with a parent does not fit if the number of the parent is above 32767, as for most of ruff_linter. (2) Lowering creates definitions, above all for lifetimes without a name. Here an item only creates one when all items before it are done, so the numbers stay those of one thread. The lifetimes that name resolution has already counted get their numbers before the threads start, so that few items have to wait. (3) That measurement was made with a busy GPU.