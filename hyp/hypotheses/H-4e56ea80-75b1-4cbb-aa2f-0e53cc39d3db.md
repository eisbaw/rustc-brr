---
id: H-4e56ea80-75b1-4cbb-aa2f-0e53cc39d3db
title: rustc can tell by itself which procedural macros read nothing but their input, so their output can be kept without a promise by the user, and edits in ruff take at least 12% less time than with the default of rustc-brr
tags:
- incremental
- macros
- edit-loop
archived: false
created_at: 2026-12-25T18:59:48.152829807+00:00
updated_at: 2026-12-25T18:59:48.152850418+00:00
kind: hypothesis
scope: GX10, idle GPU, setup rustc-brr without BRR_MACROS; medians of at least 6 rounds in turns; crates of the workspace and from crates.io
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
In ruff, keeping the output of macros that were checked by hand saves 15% to 18% after every kind of edit (candidates/suite/results/macros-ruff.jsonl). It is off by default because a wrong list silently gives old output.
Idea: Cargo builds macros with prefer-dynamic, so they use the shared standard library of the compiler, which we build. Count there each use of files, processes, network, time, random numbers, threads and untracked environment variables. If the count changes during an expansion, its output is not kept. In addition, compare the writable memory of the macro's library (.data, .bss) before and after, to find macros with a state of their own, such as enum_dispatch.
Open: macros that make system calls without the standard library (libc, rustix, getrandom), state behind pointers, and the clock, which needs no system call. A list of what a macro's library imports from libc could decide these: anything unusual means no caching. First measure which macros of the four projects would pass.