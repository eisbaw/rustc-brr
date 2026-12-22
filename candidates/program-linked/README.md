# GPU compilation through final AArch64 link

Run `nix-shell --run 'just program-linked'` in an isolated clean GX10 clone
with the [prepared toolchains and offline registry](../lexer-replay/).
The recipe restores the private compiler, rebuilds the workers and writes
the path of the trial under `runs/`. The Python entry point also accepts
`--smoke` for two traces or `--development` for debugging with prepared
workers. Only the default mode checks the clean checkout.

This experiment uses the [original Cargo workload](../original-journey/).
The CPU runs Cargo, compiles two dependencies, projects the lexer input,
publishes the Rust library metadata and prepares the consumer MIR.
After the lexer request completes, the consumer sends that MIR and three
selected archives in one packet. The worker keeps the generated object
in device memory through the [final link](../program-link/) and publishes
an executable for the AArch64 CPU. The output depends on the recorded
shared runtime libraries. Use only the pinned trusted toolchain and inputs.

**Both timing modes require a prepared workload.** Before the trials,
[setup](../iterator-cargo/run.py) calls the [dependency check](../lexer-delivery/run.py).
It builds the package with stock rustc in a separate target and extracts
the Unicode dependency identity from its metadata. The native path checks
this identity again when importing the newly compiled dependency. The
timed builds use fresh targets. The setup interval, including that stock
build, is recorded once as `pin_ns` outside both clocks. It took 425 ms
and 416 ms in E-681728f2 and E-c323c5c8 respectively. Include this cost
when evaluating first use on a new workload.

Every timing group uses fresh target directories. Cold time includes
worker and compiler startup through Cargo exit. Persistent time excludes
startup. Shutdown, input inventory, tracing, replay, and program execution
are separate. The static GNU and shared PIE services are both resident
during the persistent comparison and receive work one at a time.
Compare paired totals with stock rustc and with the CPU implementation
of the same passes. The shared GNU control is a separate link replay of
the same objects. The static GNU control runs under Cargo.

The first group warms the system. Three more groups provide an exploratory
comparison. Runtime measurements include process launch, and the PIE file
size excludes shared libraries. The application is the four-crate benchmark
named `compiler`. A speedup here cannot establish the full release-suite
target or equivalent generated code quality.
