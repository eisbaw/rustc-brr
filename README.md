# rustc-brr

A patched rustc and Cargo that make development builds of Rust projects faster: full builds 2.3x to 3.9x, and builds after an edit 3.0x to 18.6x as fast as with the official compiler.
Compile time is the only goal. **The programs themselves run slower**, because `brr build` generates code with Cranelift instead of LLVM: they took 1.4 times as long for the same work
(median of 11 tasks), and in ruff even 3.0 to 3.9 times, with about 5 times the processor time. `BRR_BACKEND=llvm brr build` [avoids that](#programs-run-slower) and gives up a part of the gain, most in ruff.
Release builds use LLVM, but we have measured neither them nor their programs.

This is research code for one fixed nightly version, on Linux. It is not a toolchain for daily work.

**The compiler is in [candidates/rustc-brr](candidates/rustc-brr/README.md)**: a patch for rustc, a patch for Cargo, a wrapper that Cargo calls instead of the
compiler, and the command `brr`, which runs them together. The other folders in `candidates` are experiments:
what helped there has moved into rustc-brr. It builds on two projects by others, [Headstart](https://github.com/PowderworksCode/headstart) and
[Cranelift](https://cranelift.dev), which generates code instead of LLVM.

```sh
candidates/rustc-brr/build.sh HEADSTART OUT WORK   # once, about 35 minutes
OUT/brr build                                      # instead of "cargo build"
BRR_BACKEND=llvm OUT/brr build                     # slower builds, faster programs
```

## Results

Three compilers build the same four Rust programs: ripgrep, which is of medium size, and the larger rust-analyzer, ruff and uv.

* **Official**: Rust 1.100.0 with default settings. It is the 1x that the others are compared with.
* **Tuned**: the same official compiler with better settings, and **nothing of our work**. It uses the linker [mold](https://github.com/rui314/mold), 8 threads for the first
  half of the compiler (the frontend), and debug information that only has line numbers. You can have this today, with Rust 1.100 and mold on the path:

  ```sh
  RUSTC_BOOTSTRAP=1 CARGO_PROFILE_DEV_DEBUG=line-tables-only \
    RUSTFLAGS="-Clink-arg=-fuse-ld=mold -Zunstable-options --jobs-frontend=8" cargo build
  ```
* **rustc-brr**: our compiler, with `brr build`. It includes the settings of "tuned", so the difference between these two is what our patches,
  Headstart, Cranelift and huge memory pages add.

![Speed-up of rustc-brr and of the tuned official compiler for four projects. The table below has the same numbers.](docs/speedups.svg)

The bars are medians. The thin black lines show the widest spread that the single builds allow: from the slowest build of a setup against the fastest of the official
compiler, to the reverse. The same as numbers, where 2x means half the time:

| | ripgrep | rust-analyzer | ruff | uv |
| --- | ---: | ---: | ---: | ---: |
| Full build from nothing: **rustc-brr** | **3.1x** | **3.9x** | **2.3x** | **2.3x** |
| tuned | 1.57x | 1.72x | 1.16x | 1.25x |
| First edit after a full build: **rustc-brr** | **3.3x** | **7.1x** | **4.2x** | **8.2x** |
| tuned | 2.0x | 1.93x | 1.48x | 2.5x |
| Edit that adds a line in a library: **rustc-brr** | **3.3x** | **7.2x** | **3.8x** | **10.4x** |
| tuned | 2.0x | 1.88x | 1.37x | 2.6x |
| Edit inside a line of a library: **rustc-brr** | **5.3x** | **8.8x** | **4.0x** | **17.5x** |
| tuned | 2.2x | 1.90x | 1.40x | 2.7x |
| New function at the end of a library file: **rustc-brr** | **6.6x** | **8.5x** | **3.5x** | **18.1x** |
| tuned | 2.2x | 2.0x | 1.35x | 2.5x |
| Edit in the program itself: **rustc-brr** | **3.0x** | **7.2x** | **6.6x** | **18.6x** |
| tuned | 2.5x | 3.9x | 3.2x | 10.4x |
| `cargo check` from nothing: **rustc-brr** | **2.0x** | **2.8x** | **1.64x** | **1.52x** |
| tuned | 1.41x | 1.59x | 1.26x | 0.99x |
| `cargo check` after an edit inside a line: **rustc-brr** | **1.87x** | **4.4x** | **2.6x** | **5.2x** |
| tuned | 0.96x | 0.93x | 0.93x | 0.91x |

### Programs run slower

The price for these builds is the speed of the programs that they make. `brr build` generates code with Cranelift instead of LLVM, and Cranelift optimizes less. The same work,
such as a search with ripgrep, took this many times as long as with a development build of the official compiler (lower is better; 11 tasks, medians of 8 rounds):

| | ripgrep | rust-analyzer | ruff | uv |
| --- | ---: | ---: | ---: | ---: |
| rustc-brr | 1.1x to 1.4x | 1.4x to 1.5x | 3.0x to 3.9x | 0.9x |
| rustc-brr with LLVM | 0.7x to 0.8x | 1.0x | 0.8x to 1.0x | 0.9x |

ruff loses most because it asks for optimized development builds (`opt-level = 1`). That makes its programs 3.6 to 4.8 times as fast with LLVM, but at most 1.2 times with Cranelift. Without that setting, those of rustc-brr take only 1.0 to 1.1 times as long as
those of the official compiler, also built without it ([data](candidates/suite/results/ruff-o0.jsonl), 5 rounds). The table has elapsed time. ruff works with several threads,
and its processor time grew to about 5 times, so expect more than in the table on a machine with fewer cores.

So each build saves time, and each run of the program costs some. If your tests or your program compute for a long time, or if your project sets `opt-level` for development builds, use
`BRR_BACKEND=llvm brr build`. With it, the same tasks took 0.7 to 1.0 times as long as with the official compiler. Why ripgrep is even
faster then, we do not know. It may come from the newer version of rustc that rustc-brr starts from.
You can also choose LLVM for single packages, with `codegen-backend = "llvm"` below `[profile.dev.package.NAME]` in `Cargo.toml`. In `[profile.dev]`, it has no effect with `brr`. The stable Cargo refuses a manifest
with this line, so do not commit it to a project that others build. `brr build --release` always uses LLVM.
How each task did is in [docs/results.md](docs/results.md#speed-of-the-programs).

### Kinds of edits

* **The first edit after a full build** also adds a line. The compiler saves some state only then, so it takes longer than the same edit later: 27% longer in uv, 0% to 4% in ruff and rust-analyzer, and not longer in ripgrep.
* **An edit that adds a line** moves all lines below it. Crates that use generic or inline functions from the same file are then compiled again, because their
  debug information contains the lines. Many real edits are like this.
* **An edit inside a line** and **a new public function at the end of a file** move no other line. They are the best cases for us: crates that do not use what has changed
  are left out, and often the program is only linked again. A new function in the middle of a file moves lines, so expect less there.
* **For an edit in the program itself**, no other crate has to be compiled, so there is nothing to leave out, and we
  gain less. It is 1.19x as fast as "tuned" in ripgrep, 1.9x in rust-analyzer, 2.1x in ruff and 1.8x in uv.
  The edited file has only 14 lines there, so these builds are almost only the linker, and mold is much faster than the default one.
* **`cargo check`** generates no code. After an edit, "tuned" is slower there than the official compiler with default settings. rustc-brr is much faster in all four projects:
  it also leaves out the check of the program if nothing that it uses has changed.
* **Building all tests** (`cargo test --no-run --workspace`) after an edit inside a line: rustc-brr is 4.0x as fast as the official compiler in ripgrep ("tuned": 2.0x), and 2.3x in ruff
  ("tuned": 1.5x). Until 2026-12-29 we gave 17x for uv here. We withdraw that: with the official compiler, building all of its tests needs more memory than our machine has free, so it mostly measured the machine. "Tuned" hardly had to wait there, and rustc-brr was 2.9x as fast as that (on 2026-12-29, not measured again).
  See [docs/results.md](docs/results.md#checks-tests-branches-and-builds-without-state).

Read these numbers with care:

* All setups took turns, with 6 builds for each value. `cargo check` is from a series of its own, for each project right after its builds (but the full builds of uv were repeated later). Differences below about 10% mean little.
* **Full builds with rustc-brr vary**, most of all in ruff, where single builds were 1.92x to 2.5x as fast as the official compiler. In the slowest one, something waited for the disk for 11% of the time.
* **A slow disk can take a part of the gain.** We measured the full builds of uv three times. In one series, builds with rustc-brr waited for the disk and were only 1.60x as fast as those of the official compiler.
  The table has the last series, with 2.3x ([all three](docs/results.md)).
* Cranelift can also be used without our work. Added to "tuned", it only makes a clear difference in ruff: full builds are 1.46x instead of 1.16x, and builds after a new function 1.56x instead of 1.35x. Elsewhere it is at most 8% faster.
* All of this was measured on one machine with 20 Arm cores. With fewer cores, expect less.

### Which one to use

| If you want | Use |
| --- | --- |
| the shortest builds | `brr build` |
| to run long tests or the program after each edit | `BRR_BACKEND=llvm brr build`. It builds about as fast after most edits, and the programs run [faster](#programs-run-slower) than with Cranelift. In ruff, builds take longer with LLVM: up to 55% after an edit, and full builds are only 1.30x. In the other three, full builds take 12% to 18% longer, and those after an edit up to 15% |
| nothing of our work | the settings of "tuned" (above). It gives 1.16x to 1.72x in full builds, 1.35x to 2.7x after an edit in a library, and 2.5x to 10.4x after one in the program itself. With `--jobs-frontend=1`, builds and checks after an edit take another 5% to 13% less time |
| builds on a server that throws everything away afterwards | `CARGO_INCREMENTAL=0 brr build`, which saved another 8% to 13% in the three larger projects |

[docs/results.md](docs/results.md) has the tables with all setups, what exactly they are, and how certain each value is.

## What makes it fast

All of these parts are in rustc-brr. The last column says how much less time a build took with this part than without it, when we added it. Values
with a star come from edits in rust-analyzer with an earlier version that used LLVM (medians of 40 rounds). We have not repeated them with Cranelift.

| Part | What it does | What it gives |
| --- | --- | --- |
| [Skipping](candidates/rustc-brr/README.md#skipping-libraries-that-nothing-has-changed-for) | Compiles a library again only if something that it used has changed. Cargo compiles every crate above an edited one | Edits: 49% less time*. Full builds: nothing |
| [Only linking](candidates/rustc-brr/README.md#programs-only-the-linker) | The same for the program: if nothing that it used has changed, only the linker runs again | Edits in a library: 45% less in ripgrep, 21% to 26% in uv, 2% to 4% in the others. Edits in the program itself: up to 9% more |
| [Headstart](https://github.com/PowderworksCode/headstart), by others | Full builds: starts crates before their dependencies are completely checked. Edits: starts the program while the library below it still generates code | Edits: 14% less*. Its share in full builds is not known |
| [Parallel metadata](candidates/rustc-brr/README.md#more-work-at-the-same-time) | Writes the metadata of a crate on several threads | Edits: 9% less* |
| [Only new results](candidates/rustc-brr/README.md#only-new-results) | After an edit, writes only the new results of its checks to the disk, not all that it remembers | Edits inside a function: 13% less in ruff, 12% in rust-analyzer and nothing certain in uv and ripgrep |
| [Macros ahead](candidates/rustc-brr/README.md#macros) | Goes on with the last output of a procedural macro while the macro runs again, and compares the two | Edits inside a function: 22% less in ruff and nothing certain in rust-analyzer, uv and ripgrep. Since it also works for macros that print positions, as those of salsa, another 9% less in rust-analyzer |
| [Parallel parsing](candidates/rustc-brr/README.md#more-work-at-the-same-time) | Reads and parses the files of a crate on all threads | Edits inside a function: 6% less in ruff and nothing certain in rust-analyzer, uv and ripgrep |
| [Early visibilities](candidates/rustc-brr/README.md#more-work-at-the-same-time) | Finds out what other crates can reach while bodies are still checked | Edits inside a function: 5% less in uv, 5% in ruff and nothing certain in rust-analyzer and ripgrep |
| [Before the plan](candidates/rustc-brr/README.md#before-the-plan) | After an edit, Cargo starts rustc for the changed crate at once, while it still reads manifests and looks for other changes | Edits inside a function: 15% less in uv, 4% in ruff and nothing certain in rust-analyzer and ripgrep |
| A faster Cargo | Link-time optimization, and the allocator mimalloc | Edits inside a function: 14% less in uv, 5% in rust-analyzer and nothing certain in ruff and ripgrep |
| [Content, not time](candidates/rustc-brr/README.md#the-time-of-a-file-is-not-its-content) | If source files only have a new time, their crates are not compiled again, except after a build script. The wrapper also keeps the last two results of each crate, so an edit that is undone needs no compiler | If all source files get a new time, as after changing to another branch and back: 3.4x to 11.8x as fast as the official compiler, and 1.49x to 6.3x as fast as "tuned". |
| [Huge memory pages](candidates/rustc-brr/README.md#huge-pages) after an edit | The wrapper asks for them for crates that it has seen before, and rustc stops when the kernel has few left | Edits inside a function: 14% less in rust-analyzer, 13% in ruff, 5% in uv and nothing certain in ripgrep, for about 10% more memory |
| Code before metadata | Generates code when the checks are done, and does not wait for the metadata | Edits inside a function: 9% less in rust-analyzer, 3% in ruff, nothing in uv |
| [Generic functions by hash](candidates/rustc-brr/README.md#generic-functions-by-hash) | Finds generic functions that another crate has compiled without reading their types | Edits: 5% to 12% less in uv, 0% to 3% in rust-analyzer |
| [Cranelift](candidates/cranelift/README.md), by others | Generates code faster than LLVM. We added that panics unwind as usual | Full builds: 40% less in ruff, and 3% to 9% in the others |
| [Same functions once](candidates/rustc-brr/README.md#functions-that-differ-only-in-names) | Cranelift compiles generic functions that only differ in names once for each crate | Full builds: about 3% less processor time in rust-analyzer and ruff, but no certain gain in time |
| [Complete units](candidates/cranelift/README.md) | Every thread translates and compiles units, instead of one that translates for all | Full builds: 15% less in ruff, 6% in ripgrep and rust-analyzer, 1% in uv |
| [Longest path first](candidates/critical-path/README.md) | Cargo starts the unit that the rest waits for longest | `cargo check` from nothing: 13% less in ruff, 14% in uv. Builds: nothing certain |
| Cheaper checks and C code | Fewer questions for the trait solver, results of queries without locks, no lints for dependencies that nobody would see, and [less work for C code](candidates/rustc-brr/README.md#c-code-of-dependencies) that dependencies bring along | Full builds, all together: 14% less in ruff, 11% in uv, 9% in rust-analyzer and nothing certain in ripgrep |
| [Memory for the next compiler](candidates/rustc-brr/README.md#memory-for-the-next-compiler) | In full builds, a compiler takes over the memory of one that has ended, in huge pages. The kernel does not have to make it anew for each of the hundreds of compilers | Full builds: 13% less in ripgrep, 9% in rust-analyzer, 9% in uv and nothing certain in ruff, for more memory at the peak |
| [Job slots at once](candidates/rustc-brr/README.md#c-code-of-dependencies) | A long build script gets all its job slots at once if the rest of the build waits for it | Full builds: 11% less in uv, nothing certain in the others |
| Work beside the lints, and no cleanup at the end | Writes metadata and collects functions while the lints run | `cargo check` after an edit: 2% to 8% less for each part that we measured. Builds after an edit: no gain, up to 3% more* |

## What did not work, or is not finished

| Idea | What came out | Now |
| --- | --- | --- |
| [Parts of the compiler on a GPU](docs/gpu-experiments.md) | No robust gain for a complete build of real packages. The same algorithm on the CPU was mostly as fast or faster | stopped |
| A GPU that turns Cranelift's intermediate code into machine code | Even if that cost nothing at all, full builds would take 10% less time in rust-analyzer, 8% in ruff and 6% in uv, and moving the data is not in that yet ([data](candidates/suite/results/build-night.jsonl)) | not built |
| [Leaving out checks of dependencies](candidates/dependency-checks/README.md) that can only report errors | Full builds: 7% to 10% less processor time, and 2% to 9% less time, partly within the noise | off by default, because it hides errors |
| [Compiling only the edited functions](candidates/edit-only/README.md) and patching the program | **Faster than rustc-brr**: 8.8x to 13.5x as fast as the official compiler, for edits in plain functions of ripgrep | a prototype, only tried in ripgrep. Line numbers and some messages can be old |
| Lowering functions (from the syntax tree to the form for the checks) on all threads | Edits inside a function: 5% more in ruff, 3% in rust-analyzer. The threads together need far more processor time than one alone | removed, after two attempts |
| Another linker: [Bald](https://github.com/kevinheavey/bald), by others, patches the last program and does not link all of it again | Edits inside a function: 19% less in uv and nothing certain in ruff, rust-analyzer and ripgrep. Edits in the program itself: 20% less in ruff, 22% more in uv and nothing certain in rust-analyzer and ripgrep. Without any linker, it would be 19% less in uv, 14% in ripgrep and nothing certain in ruff and rust-analyzer for the first kind, and 46% less in uv, 21% in ruff, 14% in ripgrep and nothing certain in rust-analyzer for the second | mold stays, because Bald is not better everywhere. You can [try it](candidates/rustc-brr/README.md#another-linker) |
| Metadata [in chunks](candidates/rustc-brr/README.md#tried-and-dropped), encoded on several threads | `cargo check` after an edit: 4% less in ruff and 3% in rust-analyzer, but 4% more in uv, in 24 rounds. Full builds: nothing | removed |
| Linking while the state for later edits is saved | Not faster in ruff. The two slow each other down | removed |
| [A faster register allocator](candidates/cranelift/README.md) in Cranelift | 1% to 3% less processor time, but programs are slow and can overflow their stack | removed |
| Asking the kernel for huge memory pages in full builds | Without a limit, ruff took 1.9 times as long. With our limit, nothing certain: 3.8% more in rust-analyzer, 1.8% more in uv, 0.1% less in ruff and 3.7% less in ripgrep | only after edits. In full builds, compilers [hand them on](candidates/rustc-brr/README.md#memory-for-the-next-compiler) instead |
| [Other build settings for the compiler](candidates/compiler-build/README.md): BOLT, mimalloc, the exact processor | Full builds of ripgrep and rust-analyzer: at most 3% less processor time in both | the official settings stay |
| Letting Rust crates start before C libraries are built | ruff and uv: not faster in an emulation of the best case, which costs a little itself | not built |
| More than 8 threads for the frontend | Full builds take 3% to 39% longer with 16 and 20, in all four projects | 8 stay |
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
* **Taking turns.** The compared setups alternate. In the newest series of builds, each one takes each place in the order equally often. In older
  ones, the order was random.
* **A fair compiler.** The compiler under test is built like the official one for 64-bit Arm, with thin LTO and profile
  guidance. The profile comes from crates that are not in the suite.
* **A control.** A second compiler is built and trained in the same way without any patch. It shows what is due to the training.
* **The same results.** After an edit, programs, messages and metadata have to match a build from nothing. For rust-analyzer, ruff and
  uv the machine code was compared after each of eight real commits with LLVM, for all four projects after each of eight with rustc-brr of 2026-12-26, and for the three larger ones after each of four with those of 2026-12-27 and 2026-12-29 and with this one. The one known difference is which library holds
  the copy of a few shared generic functions in uv. The code of these copies is the same. If a crate has errors, some messages can differ from those of
  the official compiler ([limits](candidates/rustc-brr/README.md#limits)).
* **Programs that work.** After a full build and again after an edit, all four projects' own tests have to give the results that they give with the official compiler
  ([suites.py](candidates/suite/suites.py), about 22,000 tests. Documentation tests are left out, and of uv all but the unit tests, because the others need the network).
  Real tasks have to print the same: searching with ripgrep, type checking with rust-analyzer, checking and formatting with ruff, choosing and installing packages with uv
  ([works.py](candidates/suite/works.py)). What came out is in [works.txt](candidates/suite/results/works.txt). This found a fault in casts of large floating-point numbers to 128-bit integers with Cranelift, which is fixed.
* **rustc's own tests**, about 22,000 for programs and messages (`tests/ui`). Of these, 15 do not say the same as with the unpatched compiler of the same commit. Programs that recurse or have types without end get
  another of the possible errors, and lists of what the compiler was doing when it stopped have other lines. Its tests of incremental builds all pass. With Cranelift, 636 fail, and 709 with the unpatched compiler, which cannot unwind there.
* **Cargo's own tests**, about 4,000. Our Cargo passes the same ones as without our patch. One of them compares the help text, where we have added our options. With everything that `brr` switches on, about 75 more fail, because they compare command lines, lists of files or settings
  that `brr` changes on purpose. One more had found a real fault, in `cargo clean -p`, which is fixed ([scripts for both](candidates/suite/own-tests)).
* **The tests of the standard library**, about 6,300, compiled as a development build. With Cranelift, at all optimization levels, 3 fail that compare addresses of equal constants. With LLVM and no optimization, one fails, and it also does with the official compiler.

[speedups.py](candidates/suite/speedups.py) makes the table above from the raw data, which are in seconds, and
[figure.py](candidates/suite/figure.py) the figure.

## Try it

[candidates/rustc-brr/README.md](candidates/rustc-brr/README.md) has the build steps, the tests and the full list of limits. The benchmark is described at the top of [bench.py](candidates/suite/bench.py). The compilers
that it compares are in [setups.py](candidates/suite/setups.py), with paths that you have to adapt.

The main limits:

* Programs from development builds [run slower](#programs-run-slower), and a debugger shows their lines, but no local variables.
* It is a research patch for one fixed commit of Headstart and the nightly state of rustc that belongs to it.
* The suite was only measured on Linux on 64-bit Arm. Windows and macOS are not tested.
* With Cranelift, a program that reaches one of a few processor-specific functions (`std::arch`) ends there. The build only warns, and Cargo hides that warning for dependencies. `BRR_BACKEND=llvm` avoids it.
* `brr clippy` does not work.
* A macro that reads a file without telling Cargo can keep an old result longer than with the official compiler.
* If you use the compiler without `brr`: the wrapper has to be there whenever `-Zinterface-hash` is set, because rustc alone no longer notices when
  crates do not fit together.

## Layout

| Path | Content |
| --- | --- |
| **[candidates/rustc-brr](candidates/rustc-brr)** | **The compiler: patches, wrapper, command, tests** |
| [candidates/suite](candidates/suite) | The benchmark, and its raw data |
| other folders in [candidates](candidates) | One for each experiment, many with a README |
| [hyp](hyp) | Hypotheses, conditions that refute them, and evidence |
| [backlog](backlog) | Tasks |
| [tools](tools), [benchmarks](benchmarks/README.md) | Scripts and the five small packages for the GPU experiments |
| [docs/gpu-experiments.md](docs/gpu-experiments.md) | Results and instructions for the GPU experiments |
| [RESEARCH.md](RESEARCH.md), [PRD.md](PRD.md), [TESTING.md](TESTING.md) | Aim, plan and test notes of the GPU work |
| [cruft](cruft) | Abandoned code |

The raw files behind the evidence (`hyp/assets`) are left out of the public history, because some of them name addresses and
identifiers of the machines. So `hyp check` reports them as missing, a few scripts of the GPU work do not run without them, and
commit hashes in older records are those of the private history.

The [Nix](https://nixos.org) shell in `shell.nix` has the tools for the records and the GPU experiments, not for rustc-brr. `nix-shell --run "just e2e"` compiles and runs a small program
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
