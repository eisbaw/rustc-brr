---
id: H-da32aba1-b99c-4dbc-a2a8-6f987d01bbb5
title: If rustc finds out at the start which stored results the changed inputs can reach, and keeps all others without checking or writing them again, an edit inside a function takes at least 8% less time in ruff and in rust-analyzer
tags:
- edit-loop
- dep-graph
archived: false
created_at: 2026-12-26T20:14:05.334347183+00:00
updated_at: 2026-12-26T20:14:05.334444358+00:00
kind: hypothesis
scope: GX10, idle GPU, setup rustc-brr, scenario body; medians of at least 8 rounds in turns
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
The dependency graph of ruff_linter has 3.0 million nodes and 22.6 million edges (-Zincremental-info). After an edit in one function, rustc asks for nearly every node, walks its edges, finds that nothing has changed (try_mark_green), and writes the node with new numbers into a new file. All loops over all functions pay for this: type checks, borrow checks, metadata, the collection of functions (0.58 of 2.0 s in ruff, 0.66 of 1.65 s in rust-analyzer together with the partitioning).

Instead: after lowering, the inputs (eval_always nodes) are compared with the last build. One pass over the edges marks all nodes that a changed or unknown input reaches. They go the usual way. All others are green at once, keep their numbers, and stay in the file. New nodes get higher numbers and go into another file. From time to time the graph is written anew.

Pitfalls: inputs that do not exist any more or are only known later count as changed. Nodes with messages (SideEffect) have to go the usual way, so that warnings appear again. Nodes that nobody asked for stay in the graph, today they are dropped. The pass itself reads all edges.