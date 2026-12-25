# rustc-brr

A patched rustc and Cargo that make development builds of Rust projects faster: builds from nothing, and above all the build after each edit.
Compile time is the only goal. The speed of the generated program is not, and some options give it up on purpose.

This is research code for one fixed nightly version, on Linux. It is not a toolchain for daily work.

## Results

**The fastest candidate that builds all four projects is "ours + Cranelift"**: our compiler, our Cargo, and a wrapper that Cargo calls instead of the
compiler. They build on [Headstart](https://github.com/PowderworksCode/headstart), a project by others, and generate code with Cranelift instead of LLVM.

The table says how many times as fast it is as the official Rust 1.100.0 with default settings. 2x is half the time. The projects are four Rust
programs: ripgrep is of medium size, the others are large. Below each row is the best that we get without our work, with other settings of
an official compiler, the linker mold, and Cranelift.

| | ripgrep | rust-analyzer | ruff | uv |
| --- | ---: | ---: | ---: | ---: |
| **Full build from nothing** | **2.3x** | **2.5x** | **1.79x** | **1.47x** |
| best without our work | 1.67x | 1.70x | 1.45x | 1.27x |
| **First edit after a full build** | **2.8x** | **5.3x** | **2.6x** | **5.3x** |
| best without our work | 2.2x | 1.92x | 1.46x | 2.6x |
| **Later edits inside a function of a library** | **2.8x** | **6.1x** | **2.6x** | **8.0x** |
| best without our work | 2.3x | 1.86x | 1.41x | 2.6x |
| **New public function in a library** | **2.9x** | **6.2x** | **2.7x** | **8.1x** |
| best without our work | 2.2x | 2.0x | 1.60x | 2.5x |

Read these numbers with care:

* **The later edits are the best case for us**, because no line above or below them moves. When lines move, more crates have to be compiled again. The
  first edit adds a line. For later ones, our only comparison with the official compiler is one build each with an older version: rust-analyzer
  had 5.0x instead of 6.2x then, ruff 2.0x instead of 2.5x, and uv 5.7x instead of 7.7x.
* **Our work helps most if many crates depend on the edited one**, because it leaves out those that the edit does not affect. For an edit in the
  program itself, there is nothing to leave out. There, an older version was about as fast as "tuned" (one build each, 2.7x to 4.1x).
* `cargo check` is not in the table. We have no good comparison with the official compiler yet.
* Differences below about 10% mean little. Full builds of uv are the least certain values.
* All of this was measured on one machine with 20 Arm cores. With fewer cores, expect less.

### Which one to use

| If you want | Use |
| --- | --- |
| the shortest builds | ours + Cranelift |
| to run tests or the program after each edit | ours with LLVM. It builds about as fast after most edits, and programs made with Cranelift took 1.4 to 1.9 times as long for the same work. The exception is ruff: builds after an edit take up to 29% longer with LLVM, and full builds are only 1.07x |
| nothing of our work | "tuned", which is only settings (see below). It gives 1.2x to 1.7x in full builds, and 1.4x to 2.6x after an edit |
| builds on a server that throws everything away afterwards | ours + Cranelift with `CARGO_INCREMENTAL=0`, which saves another 3% to 18% |

"Tuned" is the official compiler with the linker [mold](https://github.com/rui314/mold), 8 threads for the first half of the compiler (the frontend), and
debug information that only has line numbers. This needs a Rust 1.100 and mold on the path:

```sh
RUSTC_BOOTSTRAP=1 CARGO_PROFILE_DEV_DEBUG=line-tables-only \
  RUSTFLAGS="-Clink-arg=-fuse-ld=mold -Zunstable-options --jobs-frontend=8" cargo build
```

[docs/results.md](docs/results.md) has the tables with all six setups, what exactly they are, and how certain each value is.

## What makes it fast

These parts are in "ours + Cranelift". The last column says how much less time a build takes with this part than without it. Values with a star
come from edits in rust-analyzer with an earlier version that used LLVM (medians of 40 rounds). We have not repeated them with Cranelift.

| Part | What it does | What it gives |
| --- | --- | --- |
| [Skipping](candidates/interface-hash/README.md) | Compiles a library again only if something that it used has changed. Cargo compiles every crate above an edited one | Edits: 49% less time*. Full builds: nothing |
| [Headstart](https://github.com/PowderworksCode/headstart), by others | Full builds: starts crates before their dependencies are completely checked. Edits: starts the program while the library below it still generates code | Edits: 14% less*. Its share in full builds is not known |
| [Parallel metadata](candidates/interface-hash/README.md) | Writes the metadata of a crate on several threads | Edits: 9% less* |
| Huge memory pages after an edit | The wrapper asks for them for crates that it has seen before | Edits: 5% to 15% less in all four projects, for about 10% more memory |
| Macro output | Keeps the output of procedural macros that you declare safe for that | Edits: 3% less* |
| [Cranelift](candidates/cranelift/README.md), by others | Generates code faster than LLVM. We added that panics unwind as usual | Full builds: 40% less in ruff, and 3% to 9% in the others |
| [Complete units](candidates/cranelift/README.md) | Every thread translates and compiles units, instead of one that translates for all | Full builds: 15% less in ruff, 6% in ripgrep and rust-analyzer, 1% in uv |
| [Longest path first](candidates/critical-path/README.md) | Cargo starts the unit that the rest waits for longest | `cargo check` from nothing: 13% less in ruff, 14% in uv. Builds: nothing certain |
| Work beside the lints, and no cleanup at the end | Writes metadata and collects functions while the lints run | `cargo check` after an edit: 2% to 8% less for each part that we measured. Builds after an edit: no gain, up to 3% more* |

## What did not work, or is not finished

| Idea | What came out | Now |
| --- | --- | --- |
| [Parts of the compiler on a GPU](docs/gpu-experiments.md) | No robust gain for a complete build of real packages. The same algorithm on the CPU was mostly as fast or faster | stopped |
| [Leaving out checks of dependencies](candidates/dependency-checks/README.md) that can only report errors | Full builds: 7% to 10% less processor time, and 2% to 9% less time, partly within the noise | off by default, because it hides errors |
| [Compiling only the edited functions](candidates/edit-only/README.md) and patching the program | **Faster than the winner**: 8.8x to 13.5x as fast as the official compiler, for edits in plain functions of ripgrep | a prototype, only tried in ripgrep. Line numbers and some messages can be old |
| Finding generic functions of other crates by a hash | uv: 2% less in full builds, 5% to 12% after an edit. Edits in rust-analyzer: 1% more to 3% less | not decided |
| [A faster register allocator](candidates/cranelift/README.md) in Cranelift | 1% to 3% less processor time, but programs are slow and can overflow their stack | removed |
| Huge memory pages in full builds | 1.2 to 1.5 times as slow when free memory is in small pieces | only after edits |
| [Other build settings for the compiler](candidates/compiler-build/README.md): BOLT, mimalloc, the exact processor | Full builds of ripgrep and rust-analyzer: at most 3% less processor time in both | the official settings stay |
| Letting Rust crates start before C libraries are built | ruff and uv: not faster in an emulation of the best case, which costs a little itself | not built |
| More than 8 threads for the frontend | Full builds take 3% to 39% longer with 16 and 20, in all four projects | 8 stay |
| Lowering functions in parallel | Slower, and the same source gave different output | removed |
| Compiling procedural macros with optimization | Full builds of rust-analyzer take 17% longer | dropped |
| Keeping the state for later edits in memory instead of on the disk | Full builds: 0.6% less in rust-analyzer, 5% in ruff, 6% in uv, nothing in ripgrep | dropped. The goal was 5% in rust-analyzer |

Every row has records in [hyp](hyp). They are plain Markdown, so `grep -ri WORD hyp` finds them.

## How we measure

* **Hypotheses first.** Each idea is written down in [hyp](hyp) as plain Markdown, with a condition that would refute it, before
  it is measured. Evidence and judgments are linked to it. "Supported" often only means that something is possible, not that it
  makes a build faster.
* **Real projects.** The [suite](candidates/suite) uses ripgrep, rust-analyzer, ruff and uv.
* **Fixed scenarios.** Builds and checks from nothing, and after defined edits. Every edit puts a new text into the
  program, and the harness looks for that text in the result.
* **Taking turns.** The compared setups alternate. In the newest series, each one takes each place in the order equally often. In older
  ones, the order was random.
* **A fair compiler.** The compiler under test is built like the official one for 64-bit Arm, with thin LTO and profile
  guidance. The profile comes from crates that are not in the suite.
* **A control.** A second compiler is built and trained in the same way without any patch. It shows what is due to the training.
* **The same results.** After an edit, programs, messages and metadata have to match a build from nothing. For rust-analyzer, ruff and
  uv the machine code was compared after each of eight real commits. The one known difference is which library holds
  the copy of a few shared generic functions in uv. The code of these copies is the same. This compares builds of one setup with each other, not
  the programs of different setups. If a crate has errors, some messages can differ from those of
  the official compiler ([limits](candidates/interface-hash/README.md#limits)).

[speedups.py](candidates/suite/speedups.py) makes the table above from the raw data, which are in seconds.

## Try it

Start with [candidates/interface-hash/README.md](candidates/interface-hash/README.md). It has the build steps, the flags, the
tests and the full list of limits. The benchmark is described at the top of [bench.py](candidates/suite/bench.py). The compilers
that it compares are in [setups.py](candidates/suite/setups.py), with paths that you have to adapt.

The main limits:

* It is a research patch for one fixed commit of Headstart and the nightly state of rustc that belongs to it.
* The suite was only measured on Linux on 64-bit Arm. Windows and macOS are not tested.
* The reuse of macro output needs a promise from you: the macros that you list read nothing but their input and the environment
  variables of Cargo. If that is wrong, a program can silently keep old output.
* The wrapper has to be used whenever its compiler flag is set, because rustc alone no longer notices when crates do not
  fit together.
* **Do not switch on `-Zcranelift-single-pass-regalloc`** (`+single` in [setups.py](candidates/suite/setups.py)). Programs built with it are slow, and a
  rust-analyzer built with it overflowed its stack ([details](candidates/cranelift/README.md#a-faster-register-allocator-and-many-equal-functions)).

## Layout

| Path | Content |
| --- | --- |
| [candidates](candidates) | One directory for each experiment, many with a README |
| [hyp](hyp) | Hypotheses, conditions that refute them, and evidence |
| [backlog](backlog) | Tasks |
| [tools](tools), [benchmarks](benchmarks/README.md) | Scripts and the five small packages for the GPU experiments |
| [docs/gpu-experiments.md](docs/gpu-experiments.md) | Results and instructions for the GPU experiments |
| [RESEARCH.md](RESEARCH.md), [PRD.md](PRD.md), [TESTING.md](TESTING.md) | Aim, plan and test notes of the GPU work |
| [cruft](cruft) | Abandoned code |

The raw files behind the evidence (`hyp/assets`) are left out of the public history, because some of them name addresses and
identifiers of the machines. So `hyp check` reports them as missing, a few scripts of the GPU work do not run without them, and
commit hashes in older records are those of the private history.

The [Nix](https://nixos.org) shell in `shell.nix` provides the tools. `nix-shell --run "just e2e"` compiles and runs a small program
to check the environment. It does not test the experiments.

## Earlier work: the compiler on a GPU

The project began with another idea: to run parts of the compiler on an NVIDIA GPU. Several stages work there for restricted input, such as type inference for selected
functions, trait checks, optimization and machine code generation. The CPU still does the rest, such as
macro expansion, metadata and the other crates.

It did not pay off. To find out what the GPU itself contributes, we ran the same algorithm on the CPU as well. In most
of these comparisons the CPU was as fast or faster, and most of what looked like a gain from the GPU came from the changed
algorithm. The exceptions are small or narrow: isolated steps, or generated and very restricted programs, with the GPU
service already running. Where these experiments also counted the start of the GPU, the CPU won. We found no
robust gain for a complete build of real packages.

Results and instructions are in [docs/gpu-experiments.md](docs/gpu-experiments.md).
Clone without `--recursive`. The submodule of the GPU work points to a commit that is not on GitHub, only in a bundle in this
repository. [docs/gpu-experiments.md](docs/gpu-experiments.md#start-here) says how to restore it.

## License

[MIT](LICENSE). The patches quote a few lines of the projects that they change. rustc, its Cranelift backend and Cargo are under MIT or
Apache-2.0. regalloc2 is under Apache-2.0 with the LLVM exception, and so is our patch for it. Headstart is not part of this repository and
had no license of its own when this was written.
