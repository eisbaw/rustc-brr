# Stock Rust consumers of GPU6 and GPU7 libraries

Run `nix-shell --run 'just stock-whole'` on GX10 after preparing the
[paired release compilers](../crate-batch/README.md#measurement) and
the frozen Cargo registry sources. Stage new files before using
`just sync pin-inputs` on the source host. Rebuild the release fork
after compiler changes. The recipe rebuilds the CUDA worker and the
[harness](run.py) verifies both sysroot digests, compiler identities,
sources and worker version before compilation. It prints a new directory
under `runs/`. Only a completed run has `results.json`.

## Handoff

Select an explicit single library with `RUSTC_GPU_WHOLE` and
`RUSTC_GPU_INSTANCES=1`. Set `RUSTC_GPU_SOURCE_ABI=520023de9` and
pass an absolute `--sysroot` pointing to the verified stock stage 1.
The fork uses the existing upstream-compatible session for both native
worker and matched LLVM selections. Its dependency loader still checks
metadata versions. The harness binds the chosen path to the recorded
sysroot bytes. This is a private experiment on a matched release pair.
Matching the compiler's metadata version does not prove general ABI
compatibility.

The fork produces the unmodified unicode-xid 0.2.6 library via
[GPU6](../whole-instances/README.md) and rustc_lexer 0.1.0 via
[GPU7](../whole-lexer/README.md). Each selected invocation submits
one indexed unit to its own CUDA worker process. Host rustc performs
parsing, type and borrow checking, optimized MIR production, instance
inventory, layouts and ABI decisions, metadata encoding and archiving.
GPU6 additionally specializes the indexed templates. GPU7 receives
concrete functions. Both device paths optimize the supplied input,
lower instructions and build an ELF object. CPU rustc builds the
[consumer](client.rs), specializes its imported generic and invokes
the linker. This path does not move frontend analysis onto the GPU.

## Checks and timings

* Wrong ABI pin and mismatched sysroot must fail before dispatch.
  Default GPU6/7 libraries from the fork's own sysroot must still
  trigger E0514 in the pristine consumer. Two additional stock callers
  each receive a single direct dependency. One invokes the Unicode
  start predicate and the other invokes `first_token`. The latter
  can find unicode-xid through the transitive dependency search path.
  Each default rejection must name the intended crate in its own
  E0514 diagnostic and leave no executable. The same callers must link
  against the matched GPU archives and print `true` and `Ident 3`
  respectively. The harness runs these checks outside timing rounds
  and records them under `dependency_controls` in `results.json`.
* Diagnostic builds capture each request under an exclusive file name.
  The driver receipt, actual archived bytes and reply must agree.
  Compare mono items and symbols with LLVM using the same instance policy
  before dead code removal. Preserve pristine mono inventories separately.
  Nsight Systems replays require one upload per request, the expected
  device kernel order and identical replies.
* The stock consumer imports both crates with ordinary Rust calls.
  It tokenizes multibyte input and decodes escapes including a malformed
  escape. Trap probes on private copies verify execution of the emitted
  predicates and `first_token`. A separate probe verifies the client's
  own concrete `unescape_str` specialization against its mono listing.
* The timing screen uses fresh output directories with one excluded
  warmup and three shuffled rounds. Pristine builds and disabled builds
  each use their respective compiler throughout. The selected LLVM and
  GPU configurations use the pristine consumer. `process_sum_ns` adds
  wall times for the two consecutive library invocations and the final
  native client build including linking. This includes both worker starts
  and exits. Consumer runtime includes process launch. Diagnostics, trap
  probes and trace replays are separate. These direct compiler timings
  do not measure Cargo latency, persistent compilation or a matched CPU
  implementation of the CUDA algorithms.
