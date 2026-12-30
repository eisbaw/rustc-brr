# rustc-brr

A patched rustc and Cargo for faster development builds. Full builds are 2.3x to 3.9x as fast as with official Rust 1.100, and builds after an edit 3.0x to 18.6x.

**The catch: your programs run slower**, because `brr build` uses Cranelift instead of LLVM. The same work took 1.4 times as long (median of 11 tasks), and 3.0 to 3.9 times in ruff,
which sets `opt-level = 1` for development builds. If your project does that too, use `BRR_BACKEND=llvm` ([details](docs/details.md#programs-run-slower)). With it, programs run at normal speed, and full builds are still 1.30x to 3.5x as fast. Release builds always use LLVM, and were not measured.

This is research code for one fixed nightly, and only measured on a DGX Spark-class machine (ASUS GX10, 64-bit Arm Linux). Don't use it for daily work.

## Results

![Speed-up of rustc-brr and of the tuned official compiler for four projects. The table below has a part of the same numbers.](docs/speedups.svg)

The bars are medians, and the thin lines show the widest spread of single builds. The table below has a part of these numbers.

"Tuned" is the official compiler with better settings and nothing from this project: the linker [mold](https://github.com/rui314/mold), 8 threads for the frontend, and only line numbers
as debug information. You can have that today, with Rust 1.100 and mold in `PATH`:

```sh
RUSTC_BOOTSTRAP=1 CARGO_PROFILE_DEV_DEBUG=line-tables-only \
  RUSTFLAGS="-Clink-arg=-fuse-ld=mold -Zunstable-options --jobs-frontend=8" cargo build
```

| Times as fast as official Rust | ripgrep | rust-analyzer | ruff | uv |
| --- | ---: | ---: | ---: | ---: |
| Full build: **rustc-brr** | **3.1x** | **3.9x** | **2.3x** | **2.3x** |
| tuned | 1.57x | 1.72x | 1.16x | 1.25x |
| Edit that adds a line in a library: **rustc-brr** | **3.3x** | **7.2x** | **3.8x** | **10.4x** |
| tuned | 2.0x | 1.88x | 1.37x | 2.6x |
| Edit inside a line of a library: **rustc-brr** | **5.3x** | **8.8x** | **4.0x** | **17.5x** |
| tuned | 2.2x | 1.90x | 1.40x | 2.7x |
| `cargo check` after an edit: **rustc-brr** | **1.87x** | **4.4x** | **2.6x** | **5.2x** |
| tuned | 0.96x | 0.93x | 0.93x | 0.91x |

[All numbers](docs/results.md), and [what kinds of edits these are](docs/details.md#kinds-of-edits).

## How much of this is Cranelift?

With 20 cores, little, except in ruff. In rustc-brr, it saves 44% of the time of a full build in ruff and 10% to 15% in the others. After an edit, it saves up to 36% in ruff, and at most 13% in the others.

| Full build | ripgrep | rust-analyzer | ruff | uv |
| --- | ---: | ---: | ---: | ---: |
| official Rust with Cranelift | 1.15x | 0.99x | 1.03x | 1.04x |
| rustc-brr with LLVM | 2.7x | 3.5x | 1.30x | 2.0x |
| rustc-brr with Cranelift | 3.1x | 3.9x | 2.3x | 2.3x |

The first row is a newer nightly, because Rust 1.100 comes without Cranelift. That nightly was 2% to 9% slower with LLVM in an earlier series, so Cranelift may be a little better than it looks here.

rustc-brr uses the [official Cranelift backend](https://github.com/rust-lang/rustc_codegen_cranelift), with patches: panics can unwind, and all threads translate functions, not only one.
If both sides have Cranelift, mold and 8 threads, rustc-brr is still 1.57x to 2.3x as fast in full builds, 1.50x to 7.4x after an edit in a library, and 1.22x to 2.0x after one in the program itself.

## Where does the rest come from?

* **The settings of "tuned"** are part of rustc-brr. The rows "tuned" show what they give alone.
* **After an edit**, crates that don't use what has changed are not compiled again. If that is true for the program too, only the linker runs.
* **In full builds**, more work runs in parallel, checks are cheaper, and a compiler hands its memory on to the next one.
* **[Headstart](https://github.com/PowderworksCode/headstart), by others**, starts crates before their dependencies are completely checked. It is part of all numbers for rustc-brr. In an early test, it saved 18% of a full build of ripgrep ([record](hyp/evidence/E-540059bb-5fc5-4325-8669-5f88b84adda4.md)). Its share today is not known.

[Every part and what it gives](docs/details.md#what-makes-it-fast), and [what did not work](docs/details.md#what-did-not-work-or-is-not-finished).

## Will it be as fast on my machine?

Probably not. The numbers come from one ASUS GX10, which has the same chip as a DGX Spark, with 20 Arm cores.

* **x86-64:** not measured. Rust on x86-64 Linux already uses a faster linker (lld) by default, so mold gives less there.
* **Fewer cores:** expect less from our work, and more from Cranelift.
* **A slow disk:** in one of three series, full builds of uv were only 1.60x as fast, because they waited for the disk. The table has the last series.

## Try it

```sh
candidates/rustc-brr/build.sh HEADSTART OUT WORK   # once, about 35 minutes
OUT/brr build                                      # instead of "cargo build"
BRR_BACKEND=llvm OUT/brr build                     # slower builds, faster programs
```

[candidates/rustc-brr](candidates/rustc-brr/README.md) has the patches, the full steps and all limits. `brr` needs mold in `PATH`. The most important limits:

* A debugger shows lines, but no local variables.
* With Cranelift, a program stops if it reaches one of a few processor-specific functions (`std::arch`).
* A macro that reads a file without telling Cargo can keep an old result longer than with the official compiler.
* Full builds need more memory at their peak, for example 6.1 instead of 3.6 GB in uv.
* `brr clippy` does not work.

## How it was measured

* The setups took turns, with 6 builds for each value. The tables have medians, and differences below 10% mean little.
* After edits, programs and messages have to match a build from nothing. One difference is known: which library holds the copy of a few generic functions in uv.
* The projects' own tests, about 22,000 (of uv only the unit tests), gave the same results as with the official compiler. That was with the version of 2026-12-29.

[More about the method](docs/details.md#how-we-measure), the [benchmark](candidates/suite) with its raw data, and the [notes on each idea](hyp).

## The GPU experiments

The project began as an attempt to run parts of the compiler on a GPU. The same algorithms were mostly as fast or faster on the CPU, so this was stopped. [What came out](docs/gpu-experiments.md).

## License

[MIT](LICENSE). The patches quote a few lines of the projects that they change. rustc, its Cranelift backend and Cargo are under MIT or
Apache-2.0. regalloc2 is under Apache-2.0 with the LLVM exception, and so is our patch for it. Headstart is not part of this repository and
had no license of its own when this was written.
