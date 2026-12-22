# Cargo with two native units

Run `nix-shell shell.nix --run 'just original-journey'` in a clean GX10
clone with the [prepared compiler installations](../lexer-replay/) and
offline registry. This restores the private compiler bundle, verifies
both sysroots and builds the workers. It prints a unique experiment
directory under `runs/`. The development switch on the Python entry point
skips clean checkout restoration and cannot establish a clean replay.

The [combined service](../original-program/) compiles the original
lexer library and then the consuming program's backend. The two
submissions depend on each other. Stock rustc compiles the two other
dependencies. CPU rustc prepares the lexer input and consumer MIR and
publishes the Rust metadata. The host linker produces the executable.

Each cold sample starts before service launch or at Cargo invocation
for stock and disabled. Each persistent sample reuses the service and
starts with an empty target. Timings stop at Cargo exit. The toolchain,
external declaration capture, dependency pinning, diagnostic builds,
program verification and service shutdown are outside these intervals.
See `results.json` for the individual pairs, host timing breakdown,
Linux process-tree memory samples and startup and shutdown costs.

The edit checks use separate dependency, client and API targets. They
compare against fresh builds, test recovery from stale metadata and
archive substitutions, and count worker requests after every build.
Cargo can retain an earlier executable on failure. The harness requires
that no new executable is published. Traces and forced unwind checks
run independently of the timed pairs.

This is the four-crate benchmark named `compiler`. The five-package
release gate still requires the other workloads and runtime checks.
