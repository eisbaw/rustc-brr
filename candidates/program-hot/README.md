# GPU7 consumer code quality

Run `nix-shell --run 'just program-hot /absolute/path/to/program-linked-...'`
on GX10 with a completed [Cargo replay](../program-linked/) and its targets
intact. The compiler fork and sysroot must match. This compares the
consumer alone using the replay's static GNU release link. It accepts both
the stock lexer archive and the archive with GPU-generated object code
and original MIR exports. Each consumer starts in a fresh rustc process.
Worker startup happens before timing. No Cargo build time is inferred.

The hot candidate combines the [register placement experiment](../native-quality/)
with AArch64 pair transfers and direct conditional branches in the wide
MIR selector. The device chooses branch fallthrough, emits a local fixup,
and resolves the displacement during object emission. Larger functions
retain the long branch sequence. Compare the combined policy with the
base selector. The screen cannot isolate each change.

After warmup, three shuffled groups measure compilation, linking and
separate checked executions of the resulting binaries. The empty string
times process launch plus argument handling and output. The scaled case
repeats the frozen input 2,048 times. The independent Unicode diagnostic
uses 1,024 repetitions. Static instruction counts come from disassembly
of the consumer objects. They do not measure executed instructions.

The separate sampler records randomized main-thread wall-clock samples
for trusted, single-threaded AArch64 binaries. It uses a signal timer and
the main ELF load bias. Addresses outside named executable functions are
reported as unmapped. Profiles exclude the timed runs and cannot measure
hardware cycles.
