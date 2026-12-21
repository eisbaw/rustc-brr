# Cargo with two pre-MIR handoffs

The experiment asks whether either [resolved](../resident-analysis/README.md)
or [typed HIR](../typed-analysis/README.md) can build the complete lexer for
a normal dependent binary. **Both fail.** The recipe succeeds when it verifies
the expected refusals and positive controls. It fails on unexpected output,
including an object that would require a new metadata and import test.

## Run on GX10

Follow the [matched release compiler setup](../crate-batch/README.md#measurement)
and [frozen inputs](../../benchmarks/README.md). Use the project Nix shell
on both hosts. After staging any changes, use `just sync pin-inputs` on
the source host. In the synced checkout on GX10, with the verified control
and candidate release compilers built, run

```sh
nix-shell --run 'just analysis-journey'
```

[run.py](run.py) verifies the release compiler identities, compiles each
CUDA worker once, then creates independent Cargo targets in a new
`runs/analysis-journey-*/`. See `identity.json` for pins, hardware, flags
and worker hashes. Only a completed run has `results.json`. This path
copy changes the frozen workspace's dependency location for the experiment.
No change is made to the benchmark suite or registry cache.

## Checks

* Pristine rustc compiles each unselected unit. [The wrapper](wrapper.py)
  forwards Cargo's exact lexer invocation to the fork with the explicit
  pinned upstream ABI and stock sysroot. The fork imports Cargo's own
  unicode-xid metadata. The resolved version stops before local type checking.
  The typed version runs host type checking first. Each attempt starts with
  a new output directory for its dispatch records, image and worker output.
  The worker has no fallback. It must return 3 and Cargo must return 101.
  The test requires the absence of a lexer object, metadata, archive and
  downstream executable. Consequently there is nothing to import or run
  with either candidate, and no successful build to prime a no-op.
* Clean and edited attempts each have a separate diagnostic Cargo retry
  with fresh packing. Compare CPU and CUDA image hashes, body checks,
  inferred types, instruction facts and typed control-flow graphs. The
  edit adds a public `edit_delta()` returning 13 and calls it from the
  binary. Its body must appear in the new image and pass both workers.
* On the edited library, substitute the fork sysroot and require E0514.
  Then force a forbidden host `typeck_root` or `mir_borrowck` query.
  Both faults must stop before any image or worker submission. Removing
  the fault must restore the exact edited image and original refusal.
* Two ordinary host builds use pristine rustc and the disabled fork for
  the entire graph, respectively. Test the frozen executable and extra
  Unicode inputs after clean, edit and no-op builds. Only the library and
  caller may rebuild on edit. The archive and executable hashes must
  change and then stay fixed. A separate stock client must print 5 then
  18 twice for the pristine archives. It must reject all disabled-fork
  archives with E0514 because their compiler revision differs.

`wall_ns` spans Cargo, including the wrapper on experimental builds.
`total_ns` runs from the fork invocation through the worker exit, including
packing, file handoff and cold worker startup. `pack_ns` includes the full
driver process. Diagnostic retries add repeated work and readback. Timings
are single observations. Failed attempts end before metadata, linking and
execution and cannot establish speedup or generated code quality.
