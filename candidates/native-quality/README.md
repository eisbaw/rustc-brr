# GPU7 register placement on GX10

Run `just worker batch flat native-quality` in the GX10 Nix shell after syncing
and pinning inputs as in [source confirmation](../source-confirmation/README.md).
For another measurement of the same workers run
`python3 candidates/native-quality/run.py`. Each run prints a fresh directory
under `runs/`. Separate client and server binaries identify the experimental
build by SHA-256 of `GPU7_NATIVE_QUALITY=1:` followed by the native source
digest. The normal workers retain their original code generation policy.

The experiment changes wide MIR lowering in [compile.hpp](../whole-lexer/compile.hpp).
Incoming scalar components compete for x19–x28 alongside other whole-function
locals. An eight-byte home can also hold scalar fields, including a checked
u32 result and its overflow flag. UBFX extracts fields and BFI preserves
neighbouring bits on writes. Taking
the address of a local or passing it indirectly keeps the stack home.
Constant offsets fitting the AArch64 scaled displacement use LDR/STR
directly. Small scalar aggregates snapshot up to four fields in x9–x12
before storing, so aliasing still observes the original inputs. All decisions
are made in the existing worker pass without a host round trip.

## Reading the screen

* Frozen release `generic` uses eight CPU cores. Pristine rustc runs as-is.
  The disabled fork, materialized LLVM and four indexed worker modes use
  eight frontend workers and ranked preparation. Both GPU7 schedules apply
  the same mask (31) to the same two crates. One warmup precedes ten clean,
  balanced, randomly ordered rounds. The workers stay alive across builds.
  Startup times are in the individual daemon statistics.
* `direct/` contains rustc MIR, the real indexed inputs and objects.
  The diagnostic dump must leave request fingerprints unchanged. Both policies
  require exact CPU and CUDA reply equality, including the ELF. The Cargo
  checks bind each request to its physical worker, verify linked definitions
  and compare executable bytes and optimizer counters within each pair.
* `arithmetic-*/` tests a reduced overflow case before timing. Inlined
  core operators can carry optional overflow assertions into a release
  caller. GPU7 now follows rustc's `is_optional_overflow_check()` at the
  MIR boundary. The range 65534 through 65536 reaches an overflowing
  reference multiply in the first triple. Check wrapping behavior, an
  explicit `checked_mul` result and a mandatory divide-by-zero panic on
  the same executable. A GPU7 build requesting `-Coverflow-checks=yes`
  must still reject this unsupported profile.
* `rows.jsonl` contains raw nanoseconds, Cargo flags and worker events.
  `runtime_ns` uses the ordinary checked-process median of eleven launches
  at n=100. An additional process runs at n=225. The n=0 latency includes
  startup, parsing and output. It estimates launch overhead.
* `probe-*/` builds a separate copy that repeats the same expression with
  runtime arguments. Rust's monotonic clock spans argument parsing and the
  computation through checksum accumulation, excluding process launch and
  printing. The timer reports per-iteration costs at n=100 (ten iterations)
  and n=225 (three). Mixed inputs with different answers check the checksum
  path. A deliberate wrong expectation must fail on the experimental binary.
* `results.json` reports medians and paired bootstrap intervals. The
  preregistered comparison against the old GPU7 requires CPU/CUDA agreement,
  correct answers, no median slowdown on either input and at most 5% more
  median clean wall time. The separate quality test requires the upper
  95% bound of experimental GPU7 / stock checked-process time to be ≤1.05.
  This single-package warm screen cannot establish a full-suite build win.

The SSA `spills` counter counts eligible, referenced locals left in memory.
Changing eligibility changes its denominator. Compare aggregate frame
bytes and disassembly alongside this count. Static memory instructions
are not executed memory-operation counts.
