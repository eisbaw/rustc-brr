# Where can the GPU take over from rustc?

Run `just query-schedule` in the GX10 Nix shell after syncing, pinning
inputs and preparing the [release pair and measureme tools](../source-confirmation/README.md).
The runner checks the installed compiler pair, native worker version and
frozen outputs. Reserve space for the raw profiles. The analysis can take
several minutes. Results go to a new `runs/query-schedule-*` directory.

For each of generic and derive-json, use pristine rustc and the disabled
fork. Each gets one clean release build for elapsed time, one with the
standard stage events and Cargo timings, and one with additional events
for itertools or serde_core. The second compiler is the instrumented
sibling. Both already have these optional providers. The switches leave
the installed pristine binary untouched. Neither path invokes the GPU.

## What is observable

The pinned compiler paths below are relative to
[compiler](../resident-mir/rust/compiler). Each process has its own ID space.

| Event | Producer |
| --- | --- |
| Provider, cache hit and wait | rustc_query_impl/src/execution.rs, query_provider, query_cache_hit and query_blocked |
| required_analysis and MIR_checking | rustc_interface/src/passes.rs, run_required_analyses |
| Type checks | rustc_hir_analysis/src/lib.rs, check_crate and rustc_hir_typeck/src/lib.rs, typeck_root |
| MIR construction | rustc_mir_transform/src/lib.rs, mir_built |
| Borrow checks | rustc_borrowck/src/lib.rs, mir_borrowck |
| Metadata | rustc_metadata/src/rmeta/encoder.rs, generate_crate_metadata |

[decode.rs](decode.rs) preserves rustc's invocation IDs, display keys,
intervals, threads and cache hits. It infers parents by same-thread nesting.
[roots.py](roots.py) checks caller edges against activity parents and removes
one real dependency to test the check. It projects observed dependencies
through intermediate queries onto type checking, MIR construction and
borrowing. The output counts provider invocations, so one Rust function
can contribute several nodes. Closure bodies may share an inference root.
Durations are inclusive and overlap.

The batch widths in `batches.json` assume every non-body dependency can be
satisfied as soon as its recorded body prerequisites finish. Cross-thread
causality and hits without visible producers remain incomplete. Treat
widths as scheduling opportunities. The compiler must still discover
roots and resolve dependencies during a live compile.

## Reading estimates.json

[replay.py](replay.py) applies changes jointly to the stage trace using
the [Cargo schedule](../coverage-model/schedule_model.py), including
metadata releases, overlaps, idle gaps and rounded unit timestamps.
The resolved cut removes the full required_analysis interval including
nested work, plus eligible later stages. Typed starts at MIR_checking.
Earlier work stays charged. The backend cut removes the eligible MIR
optimization, mono, lowering, LLVM and emission spans after the first cut.
The host-metadata variation retains the separate metadata stage.

The result gives the potential saving at zero replacement cost and
remaining critical-path time to halve that recorded build. Timing with
profiling can be substantially slower than a bare build. See
[the GX10 observations](../../hyp/evidence/E-50adcb4d-bab4-443a-a017-86544840394d.md)
for measured overheads and the archived graph input.
