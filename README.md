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

## How we measure

* **Hypotheses first.** Each idea is written down in [hyp](hyp) as plain Markdown, with a condition that would refute it, before
  it is measured. Evidence and judgments are linked to it. At the time of writing, 167 hypotheses are supported, 86 falsified
  and 35 not tested yet. Another 4 are weakened and 2 inconclusive. "Supported" often only means that something is possible,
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

**These numbers are PRELIMINARY: one measurement each, and without the new order of units in Cargo. A comparison with
several rounds is still running.**

The raw data are in [the records](hyp/data/D-88ab6adb-7357-4358-b6ae-d6f460410a3e.md).

Times are in seconds, on a small workstation with 20 Arm cores (a GX10). "Official" is Rust 1.100.0 with default settings. "Tuned" is the same compiler with
the mold linker, huge pages, 8 frontend threads and only line tables as debug information. "Ours" is our compiler with the
same settings as "tuned". The edit is in the body of a function in a library.

| Project | Scenario | Official | Tuned | Ours |
| --- | --- | ---: | ---: | ---: |
| ripgrep | build from nothing | 4.56 | 2.59 | 2.16 |
| ripgrep | check after an edit | 0.25 | 0.22 | 0.23 |
| rust-analyzer | build from nothing | 40.98 | 22.59 | 17.41 |
| rust-analyzer | build after an edit | 11.95 | 5.51 | 1.93 |
| ruff | build from nothing | 30.32 | 25.34 | 29.30 |
| ruff | build after an edit | 6.51 | 4.37 | 2.56 |
| uv | check from nothing | 23.06 | 22.91 | 26.00 |
| uv | build after an edit | 10.00 | 3.72 | 1.30 |

In short: the gains after an edit are large in the bigger projects. From nothing, we are ahead of the tuned official compiler
only for ripgrep and rust-analyzer. For ruff and uv we are level or behind.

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
| [hyp](hyp) | Hypotheses, conditions that refute them, evidence and raw data |
| [backlog](backlog) | Tasks |
| [tools](tools), [benchmarks](benchmarks/README.md) | Scripts and the five small packages for the GPU experiments |
| [docs/gpu-experiments.md](docs/gpu-experiments.md) | Results and instructions for the GPU experiments |
| [RESEARCH.md](RESEARCH.md), [PRD.md](PRD.md), [TESTING.md](TESTING.md) | Aim, plan and test notes of the GPU work |
| [cruft](cruft) | Abandoned code |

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
