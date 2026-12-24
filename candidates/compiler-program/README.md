# The compiler package and its lexer in one CUDA context

This candidate targets the frozen four-package Cargo benchmark called
`compiler`. Its binary counts identifiers with rustc_lexer. It does not
build rustc itself. Prepare and pin the [paired release toolchains](../../docs/gpu-experiments.md)
and offline registry first. From the synchronized checkout on GX10 run

```sh
nix-shell --run 'just compiler-program'
```

The whole-worker prerequisite provides the standalone GPU7 capture worker and the IPC
client used by the fork. The program-worker prerequisite builds the two combined servers. Repeat
both builds when the native source fingerprint changes. The benchmark writes
a new directory below `runs/`. The protocols assume trusted same-user peers
and local files. The absolute sysroot argument and compiler version checks
in the fork are only admission checks. The experiment pins the sysroot
contents and compiler builds separately.

## Ownership and transfers

* Cargo, bench_input and unicode_xid run on CPU. The lexer uses the
  [pinned library path](../lexer-library/). CPU rustc expands and resolves
  source. The typed variant also runs host inference. A single upload starts
  the resident region. One terminal copy returns the module. CPU rustc
  encodes metadata including the forwarding bodies and publishes the archive.
* Cargo starts the consumer after that publication. CPU rustc prepares
  monomorphized MIR, including borrow checking and instance collection.
  GPU7 consumes one indexed packet and emits the complete native object,
  including entry, allocator shims and exception tables. The last kernel
  writes mapped memory. The CPU links with the system runtime, Rust libraries
  and dependencies. See the [symbol and relocation audit](manifest.py).
* One service thread handles both requests in order. Separate Nsight runs
  check CUDA context identity, kernel order and transfer sizes. Neither a
  context switch between compilers nor simultaneous compilation of these
  dependent units is needed. The host still serializes two packets.
  [Independent units](../lexer-wide/) are a separate experiment.

## Reading the measurements

Each group uses distinct empty targets, eight Cargo jobs, 16 requested CGUs,
release optimization and unwinding. The first randomized group warms the
machine. The next three supply paired ratios and medians. A cold trial
charges the selected server and all selected compiler processes through
readiness. Shutdown follows the build. Persistent trials use the same
processes across fresh targets. Registry and OS caches are warm. Tool
installation, external schema and reference pin generation (including a
control build) are separate. The console prints individual Cargo trial
durations before startup charges. Compare the total times in `results.json`.

A final suffix of `stock` selects pristine rustc for the consumer. The
`llvm` control runs that consumer with the pinned fork and LLVM selector.
The `native` variant runs the same native schedules on CPU or CUDA for
both units. Compare generated runtime on the amplified input independently
of build speed. The [untimed controls](probes.py) include a forced panic
after acquiring the input, symbol traps, pristine archive import, missing
and crossed consumer replies, a wrong pin, relative sysroot and ordinary
fork isolation. The audit covers this pinned graph and specific paths.
It cannot prove all indirect dispatch, cleanup behavior or Rust semantics.
