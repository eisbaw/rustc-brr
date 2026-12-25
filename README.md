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
  it is measured. Evidence and judgments are linked to it. At the time of writing, 169 hypotheses are supported, 99 falsified
  and 46 not tested yet. Another 5 are weakened and 4 inconclusive. "Supported" often only means that something is possible,
  not that it makes a build faster.
* **Real projects.** The [suite](candidates/suite) uses ripgrep, rust-analyzer, ruff and uv.
* **Fixed scenarios.** Builds and checks from nothing, and after defined edits. Every edit puts a new text into the
  program, and the harness looks for that text in the result.
* **Taking turns.** The compared setups alternate, in a random order in each round and scenario.
* **A fair compiler.** The compiler under test is built like the official one for 64-bit Arm, with thin LTO and profile
  guidance. The profile comes from crates that are not in the suite.
* **A control.** A second compiler is built and trained in the same way without any patch. It shows what is due to the training.
* **The same results.** After an edit, programs, messages and metadata have to match a build from nothing. For rust-analyzer, ruff and
  uv the machine code was compared after each of eight real commits. The one known difference is which library holds
  the copy of a few shared generic functions in uv. The code of these copies is the same. All this compares builds of one setup with
  each other. It does not show that programs from different setups behave the same: with the single-pass allocator of
  Cranelift, they need more stack.

## Results so far

How many times as fast as the official compiler? 2x is half the time, and below 1x is slower. The best value of each row is bold.

**Which of our setups to use:** to edit, build and try something out, "ours + Cranelift", with Cranelift's default register allocator. If your
tests or programs run for long, "ours" with LLVM. Dev builds of ripgrep and rust-analyzer made with Cranelift took 1.4 to 1.9 times as long for the
same work as those made with LLVM (medians of 3 rounds).

**The last column is from before a change.** It was measured with another register allocator of Cranelift, the single-pass allocator. We have given
that up, because it makes programs even slower, and a rust-analyzer built with it crashed: see the [main limits](#try-it). In a later series of 6
rounds, full builds of ripgrep and rust-analyzer took 2% longer with the default allocator, and builds after an edit inside a function did not take
longer. ruff and uv are being measured.

Medians of 3 rounds, with more for full builds: 7 for ruff and uv, and with ours + Cranelift 7 for ripgrep and rust-analyzer and 11 for ruff and
uv. We added rounds because the first three varied a lot in ruff and uv. The last four of ours + Cranelift are from a separate series, right after
the others. One build of the official compiler in uv is left out because a file search ran beside it. It would change two values by 0.01x.

Another program holds most of the memory of this machine and uses its GPU. Builds only count if the GPU was idle, because it shares the memory.
Little memory is left for files on their way to the disk, and the disk is slow at times. In more than a third of all full builds, and in 27 of 45
of those of uv, something waited for it for more than 3% of the time. That hits the fastest setups most: with ours + Cranelift, the slowest full
build took 1.3 times as long as the fastest in ruff, and 1.5 times in uv, while those of the official compiler differ by at most 7%. So the values
for full builds of uv are the least certain ones. After an edit, the rounds mostly differ by less than 5%, in ripgrep by up to 14%.

### Full build from nothing

No build folder exists. Everything is compiled, dependencies included.

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | Ours | Ours + Cranelift (single-pass) |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.15x | 1.58x | 1.67x | 2.2x | **2.4x** |
| rust-analyzer | 0.99x | 1.72x | 1.69x | 2.5x | **2.7x** |
| ruff | 1.03x | 1.17x | 1.45x | 1.10x | **1.88x** |
| uv | 1.01x | 1.20x | 1.27x | 1.29x | **1.42x** |

### Edit inside a function of a library

The usual step while developing: change a line in a library that many crates use, then build the program again.

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | Ours | Ours + Cranelift (single-pass) |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.32x | 2.2x | 2.3x | 2.3x | **2.4x** |
| rust-analyzer | 1.16x | 1.90x | 1.85x | 5.0x | **5.3x** |
| ruff | 0.90x | 1.41x | 1.35x | 2.2x | **2.2x** |
| uv | 1.14x | 2.6x | 2.5x | 7.2x | **7.2x** |

### Change of the interface of a library

The library gets a new public function, and uses it. Without our wrapper, Cargo compiles all crates above it again.

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | Ours | Ours + Cranelift (single-pass) |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.36x | 2.1x | 2.2x | 2.3x | **2.5x** |
| rust-analyzer | 1.12x | 1.89x | 1.83x | 4.9x | **5.3x** |
| ruff | 1.03x | 1.36x | 1.60x | 2.0x | **2.4x** |
| uv | 1.10x | 2.5x | 2.3x | 7.0x | **7.1x** |

* **Official**, which is 1x: Rust 1.100.0 with default settings.
* **Tuned**: the same compiler with the mold linker, 8 frontend threads, and only line tables as debug information, so a debugger shows lines
  but no variables. This needs none of our work, only a nightly compiler or `RUSTC_BOOTSTRAP=1`. On x86-64 Linux, Rust already uses a faster
  linker (lld) by default, so mold will give less there than here on 64-bit Arm.
* **Ours**: our compiler, wrapper and Cargo with the settings of "tuned". This includes [Headstart](https://github.com/PowderworksCode/headstart),
  which is not our work. Cargo also knows from earlier builds how long each crate takes, even for a full build. And the output of macros is
  reused for a list of crates that we have checked by hand ([setups.py](candidates/suite/setups.py)); see the limits below.
* **+ Cranelift**: with Cranelift, also not our work, instead of LLVM. The stable release has no Cranelift, so the first two columns with it use
  the official build of a newer commit. In an earlier and less careful series, that commit was 2% to 9% slower in full builds with LLVM, so
  its Cranelift may be a little better than it looks here. On the other hand, it cannot unwind: a panic always ends the program, even inside
  `catch_unwind`. In ours, panics work as usual, which costs time. In these numbers, ours also has the single-pass register allocator; the first
  two columns with Cranelift do not.

What we see in them:

* For full builds, our setup with Cranelift, still with the single-pass allocator, was the fastest in all four projects, at 1.4x to 2.7x. The
  settings and Cranelift alone, without any of our work, already give 1.3x to 1.7x. On top of that, our setup, which includes Headstart, is 1.6x
  as fast in rust-analyzer, 1.5x in ripgrep, 1.3x in ruff and 1.1x in uv. This series does not show how much of that is Headstart.
* **Full builds are mostly faster because more runs at the same time, not because there is less work.** All this was measured with 20 cores.
  Compared with the official compiler, ours needs 1.1 to 1.3 times the processor time with LLVM, about the same as "tuned", and 0.6 to 1.1 times
  with Cranelift. Cranelift alone saves 11% to 46% of the processor time in the official compiler, but with this many cores, full builds of the
  three larger projects hardly get shorter from that. The exception is ruff, where most of the gain with Cranelift is less work. With fewer cores,
  expect less from our setup and more from Cranelift.
* Without Cranelift, our full build of ruff is slower than the tuned compiler, although both need the same processor time. We do not know why yet.
* After an edit, there is less work to do. "Tuned" already helps a lot: inside a function, it saves more seconds than all that comes after it. In
  the three larger projects, ours, with Headstart, is then 1.6x to 2.9x as fast as "tuned" with the same code generator, and 1.5x to 3.0x when the
  edit changes the interface. In ripgrep it is hardly faster (1.03x to 1.15x).
* After an edit, Cranelift alone makes the official compiler 1.10x to 1.16x as fast in rust-analyzer and uv. In ruff, it is slower when the edit
  is inside a function.
* Huge pages are not among the settings, because their effect is hard to predict. In two pairs of builds each of rust-analyzer and uv, they made
  our full builds 1.2x to 1.5x slower ([data](candidates/suite/results/huge-pages.txt)): free memory was in small pieces, and many compilers at
  once looked in vain for blocks of 2 MB. A few hours earlier, in a single round with them, full builds of the tuned compiler had taken 5% to 9%
  less time than in these tables, and builds after an edit about 10% less. We are testing that directly.

Measured on a small workstation with 20 Arm cores (a GX10). Before each build, the files of all other setups are taken out of memory, and its own
are read in, as on a machine with a single setup. The raw data, in seconds, are in
[final.jsonl](candidates/suite/results/final.jsonl), and [speedups.py](candidates/suite/speedups.py) makes these tables from them.

## Try it

Start with [candidates/interface-hash/README.md](candidates/interface-hash/README.md). It has the build steps, the flags, the
tests and the full list of limits. The benchmark is described at the top of [bench.py](candidates/suite/bench.py). The compilers
that it compares are in [setups.py](candidates/suite/setups.py), with paths that you have to adapt.

The main limits:

* It is a research patch for one fixed commit of Headstart and the nightly state of rustc that belongs to it.
* **Do not switch on `-Zcranelift-single-pass-regalloc`** (`+single` in [setups.py](candidates/suite/setups.py)). It is off unless you ask for it, but the
  last column of the tables was measured with it. In ripgrep and rust-analyzer, it saves about 2% of the time of a full build. But the programs need
  more stack: a rust-analyzer built with it overflowed its stack in all 4 runs when it analysed its own crate `syntax`. And they are slow: even
  with our [patch](candidates/cranelift/README.md) against the overflow, that analysis takes 347 s, instead of 182 s with the default allocator
  and 120 s with LLVM.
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
Apache-2.0. regalloc2 is under Apache-2.0 with the LLVM exception, and so is our patch for it. Headstart is not part of this repository and
had no license of its own when this was written.
