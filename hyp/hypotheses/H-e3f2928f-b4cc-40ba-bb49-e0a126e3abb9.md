---
id: H-e3f2928f-b4cc-40ba-bb49-e0a126e3abb9
title: If rustc writes the library while it saves the state for later edits, builds after an edit inside a function take at least 7% less time in rust-analyzer and at least 9% less in ruff
tags:
- incremental
- parallel
- edit-loop
archived: false
created_at: 2026-12-25T11:32:43.639466789+00:00
updated_at: 2026-12-25T11:32:43.639487438+00:00
kind: hypothesis
scope: GX10 with another program that holds most of the memory, idle GPU; our optimized compiler with Cranelift, its default register allocator, complete units and the wrapper that asks for huge pages after an edit (ours+all+best+complete+clif+again+path), with and without the new flag; medians of at least 6 rounds, setups taking turns
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
candidates/suite/results/phases.txt: at the end of such an edit, three things run one after the other. In rust-analyzer, saving the state takes 0.20 s, writing the library 0.13 s and linking the program 0.17 s, of 1.94 s. In ruff it is 0.39, 0.27 and 0.15 of 2.90 s, in uv 0.05, 0.03 and 0.25 of 1.38 s. The program's rustc already runs and waits for the lock that the library's rustc gives up when the library is written. Nothing in the library depends on the state. If both start at the same time, the end is max(state, library + program) instead of their sum: 0.20 s less in rust-analyzer (10%), 0.39 s in ruff (13%) and 0.05 s in uv (4%) at best. H-9d4b0757 expected 2 to 3%, because it left out that the program waits, too. All data of the compilation stay in memory while the library is written, but with -Zfast-exit they do so already.