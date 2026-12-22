# Removing empty unwind paths on the device

Run `nix-shell shell.nix --run 'just lexer-inline'` on GX10 after preparing
the pinned stage 1 builds and the offline registry. This variant inserts
`runtimeInline` between local declaration and block emission. It runs one
block of 128 CUDA threads per body. The GPU checks the reserved cleanup PC
and its predecessors, removes a bare resume block and renumbers successors.
Opcode 22 encodes a call whose unwind continues directly to the caller.
It retains the original arguments, substitutions and normal edge.
The compiler accepts that opcode only in the selected export experiment.

The pinned MIR inliner charges 50 for a call into a cleanup and 45 for
a resume terminator. Removing both costs can change what an independent
stock client inlines. The client still runs rustc's own optimizer. The GPU
does not make the downstream compiler's inlining decisions.

* `measurements.json` contains CPU and CUDA worker samples and the separate
  device timeline. Inputs include the original source, an edited Unicode
  case and an invalid borrow.
* `comparison/` retains the previous CPU schedule and new CPU and CUDA
  schedules. The reader checks the entire old graph under the permitted
  block mapping. Stock clients exercise the published archives and compare
  original and edited programs, borrowed values, closures and unwind paths.
* `results.json` compares full mono keys and direct calls touching
  `rustc_lexer` for both clients. Client runtime includes process launch
  and output collection, with five shuffled groups after one warmup.
  The two metadata inventories use the fork's ordinary encoder path with
  its own dependency and the accelerated path with its stock-compatible
  dependency. Table differences compare row presence by definition index,
  path and table. Equal membership alone cannot establish equal payloads.

All checks target the pinned lexer. A general cleanup pass must preserve
destructors, termination paths and any cleanup with observable effects.
