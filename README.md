# rustc-brr

rustc-brr is a collection of experiments to make Rust compile faster. They cover two situations: the loop of editing,
compiling and running, and builds from nothing. The subject is compile time. The speed of the generated program is
not a goal, and some experiments give it up on purpose.

This is research code. It is not a toolchain to use for daily work.

## What we have done

The work changes rustc and what is around it. It runs on the processor, on Linux:

* [candidates/interface-hash](candidates/interface-hash/README.md) is a patch for rustc and a wrapper around it. Cargo
  compiles every crate above an edited library again. The wrapper compiles a library again only if something that it used
  has changed.
* The same patch lets rustc do more at the same time, for example write metadata while it generates code.
* It can also reuse the output of procedural macros that you declare safe for that.
* All of this builds on [Headstart](https://github.com/PowderworksCode/headstart), a project by others, which starts dependent crates before
  their dependencies are completely checked.
* [candidates/critical-path](candidates/critical-path/README.md) is a patch for Cargo that starts the longest chain of units first,
  with times that it remembers from earlier builds.
* [candidates/cranelift](candidates/cranelift/README.md) is about Cranelift, a code generator by others that can replace LLVM. It holds
  an analysis and a patch that lets every frontend thread of rustc generate code, with LLVM as well.
* [candidates/dependency-checks](candidates/dependency-checks/README.md) leaves out checks of crates from crates.io that can only report errors, such
  as the borrow checker. This is off by default and not in the numbers below: if a dependency does have such an error, nobody tells you.
  Your own code is still checked in full.

## How we measure

* **Hypotheses first.** Each idea is written down in [hyp](hyp) as plain Markdown, with a condition that would refute it, before
  it is measured. Evidence and judgments are linked to it. At the time of writing, 170 hypotheses are supported, 94 falsified
  and 42 not tested yet. Another 4 are weakened and 2 inconclusive. "Supported" often only means that something is possible,
  not that it makes a build faster.
* **Real projects.** The [suite](candidates/suite) uses ripgrep, rust-analyzer, ruff and uv.
* **Fixed scenarios.** Builds and checks from nothing, and after defined edits. Every edit puts a new text into the
  program, and the harness looks for that text in the result.
* **Taking turns.** The compared setups alternate, in another random order in each round and scenario.
* **A fair compiler.** The compiler under test is built like the official one for 64-bit Arm, with thin LTO and profile
  guidance. The profile comes from crates that are not in the suite.
* **A control.** A second compiler is built and trained in the same way without any patch. It shows what is due to the training.
* **The same results.** After an edit, programs, messages and metadata have to match a build from nothing. For rust-analyzer, ruff and
  uv the machine code was compared after each of eight real commits. The one known difference is which library holds
  the copy of a few shared generic functions in uv. The code of these copies is the same.

## Results so far

How many times as fast as the official compiler? 2x is half the time, and below 1x is slower. The best value of each row is bold.

**These numbers are preliminary: every build was timed once.** More rounds follow. Differences of less than about 10% mean nothing yet.

### Full build from nothing

No build folder exists. Everything is compiled, dependencies included.

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | Ours | Ours + Cranelift |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.15x | 1.65x | 1.82x | 2.0x | **2.3x** |
| rust-analyzer | 1.01x | 1.87x | 1.86x | 2.4x | **2.6x** |
| ruff | 1.01x | 1.20x | 1.56x | 1.03x | **1.59x** |
| uv | 1.03x | 1.29x | 1.33x | 1.32x | **1.43x** |

Since then, full builds have become faster. This table compares our setup with itself, with and without the
[newest changes](candidates/cranelift/README.md), in medians of 3 to 4 rounds. These gains are not in the tables on this page:

| Project | Ours | Ours + Cranelift |
| --- | ---: | ---: |
| ripgrep | 1.11x | 1.11x |
| rust-analyzer | 1.09x | 1.09x |
| ruff | 1.05x | **1.17x** |
| uv | 1.11x | 1.02x |

Most of it comes from generating code on several threads. With Cranelift, a faster register allocator is switched on as well, which Cranelift
already had. With Cranelift, builds after an edit take about as long as before. With LLVM, some take longer, by up to 10%.

### Edit inside a function of a library

The usual step while developing: change a line in a library that many crates use, then build the program again.

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | Ours | Ours + Cranelift |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.22x | 2.3x | 2.2x | 2.4x | **2.7x** |
| rust-analyzer | 1.10x | 2.1x | 2.1x | **6.2x** | 5.9x |
| ruff | 0.86x | 1.50x | 1.49x | **2.7x** | 2.6x |
| uv | 1.15x | 3.0x | 2.8x | **8.1x** | 8.1x |

### Change of the interface of a library

The library gets a new public function, and uses it. Without our wrapper, Cargo compiles all crates above it again.

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | Ours | Ours + Cranelift |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.34x | 2.2x | 2.3x | 2.4x | **2.6x** |
| rust-analyzer | 1.09x | 2.0x | 2.1x | 5.4x | **5.7x** |
| ruff | 1.02x | 1.48x | 1.71x | 2.1x | **2.3x** |
| uv | 1.08x | 2.6x | 2.5x | **7.8x** | 7.4x |

* **Official**, which is 1x: Rust 1.100.0 with default settings.
* **Tuned**: the same compiler with the mold linker, huge pages, 8 frontend threads, and only line tables as debug information. This needs none
  of our work, only a nightly compiler or `RUSTC_BOOTSTRAP=1`.
* **Ours**: our compiler, wrapper and Cargo with the settings of "tuned". This includes [Headstart](https://github.com/PowderworksCode/headstart),
  which is not our work. Cargo also knows from earlier builds how long each crate takes, even for a full build.
* **+ Cranelift**: with Cranelift, also not our work, instead of LLVM. The stable release has no Cranelift, so the first two columns with it use
  the official build of a newer commit. In an earlier and less careful series, that commit was 4% to 10% slower in full builds with LLVM, so
  its Cranelift may be a little better than it looks here. On the other hand, it cannot unwind: a panic always ends the program, even inside
  `catch_unwind`. In ours, panics work as usual, which costs time.

What we see in them:

* For full builds, our setup with Cranelift is the fastest in all four projects, at 1.4x to 2.6x. The settings and Cranelift alone, without any of
  our work, already give 1.3x to 1.9x. On top of that, our setup adds a lot in ripgrep and rust-analyzer, little in uv, and next to nothing in ruff.
* Without Cranelift, our full build of ruff is slower than the tuned compiler. Our setup runs more compilers at the same time and needs more
  memory, and it had to wait for memory there. Another program takes up most of the memory of this machine.
* Huge pages, one of the settings, can backfire. On fresh memory, they had made builds about 10% faster. After this machine had run for four weeks, they made
  full builds 1.2x to 1.5x slower, because the kernel looked in vain for free blocks of 2 MB ([data](candidates/suite/results/huge-pages.txt)).
  The next series does without them.
* After an edit, "tuned" already saves more seconds than all that comes after it. In the three larger projects, ours, with Headstart, is then
  1.8x to 3x as fast as "tuned" when the edit is inside a function, and 1.4x to 3x when it changes the interface. In ripgrep it is hardly faster.
* Cranelift alone changes little in the official compiler for the three larger projects. After an edit in ruff, it was even slower.

Measured on a small workstation with 20 Arm cores (a GX10). Before each build, the files of all other setups are taken out of memory, and its own
are read in, as on a machine with a single setup. The raw data, in seconds, are in
[baselines.jsonl](candidates/suite/results/baselines.jsonl), and [speedups.py](candidates/suite/speedups.py) makes these tables from them.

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
Apache-2.0. Headstart is not part of this repository and had no license of its own when this was written.
