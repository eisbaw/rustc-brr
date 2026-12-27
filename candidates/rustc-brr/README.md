# rustc-brr: the candidate

This folder is the whole compiler that the [main README](../../README.md) talks about: one patch for rustc, one for Cargo, a wrapper that Cargo calls
instead of the compiler, one command that puts them together, and the tests. The other folders in [candidates](..) are experiments. What helped
there has moved here.

| File | What it is |
| --- | --- |
| [brr](brr) | the command to use. All flags for a build are set here, and the benchmark runs exactly this |
| [rustc.patch](rustc.patch) | for the rustc of Headstart |
| [cargo.patch](cargo.patch) | for the Cargo of Headstart: `-Zcritical-path` |
| [wrapper.rs](wrapper.rs) | decides for each crate if it has to be compiled, and links programs again |
| [build.sh](build.sh) | builds all of it. It calls [optimized.sh](optimized.sh) and [train.sh](train.sh), which build the compiler with profiles |
| [tests](tests) | `tests.sh OUT CARGO` runs all of them |

[Headstart](https://github.com/PowderworksCode/headstart) and [Cranelift](https://cranelift.dev) are not our work. Headstart lets crates start before
their dependencies are finished. Cranelift generates code faster than LLVM, and programs that run slower.

## Build and use

1. Check out Headstart at the commit that `build.sh` names, and run its `scripts/setup.sh`.
2. `build.sh HEADSTART OUT WORK` needs about 35 minutes on 20 cores. Without `WORK`, it makes a slow test build. `OUT` is a complete copy, and an old one is
   only replaced when the new one is ready. After an update, `brr` compiles everything again, also in old target directories.

```sh
OUT/brr build          # or check, test, run, doc, but not clippy. The linker mold has to be in PATH
```

`brr` sets everything else. `--release` works as well, but uses LLVM and gains less, and we have not measured it. These variables change what `brr` does:

| Variable | Effect |
| --- | --- |
| `BRR_BACKEND=llvm` | LLVM instead of Cranelift in dev builds, too: faster programs, and slower full builds |
| `BRR_LOG=FILE` | says for each library and program why it was compiled, or "same" if it was left out or only linked |

If something seems wrong, delete the target directory. Outside of it, there is only a file with the times of earlier builds
(`$CARGO_HOME/.unit-times`), which can only change the order of the work.

## What is in it

| Part | Flag | What it does |
| --- | --- | --- |
| Skipping | `-Zinterface-hash`, `-Zstable-impl-numbers`, the wrapper | leaves out libraries for which nothing has changed that they had used |
| Only linking | the wrapper, with `-Zkeep-link` | does the same for programs, which are then only linked again |
| Early start | Headstart's `-Zheadstart` | crates start on early metadata of their dependencies |
| Longest path first | `-Zcritical-path` of Cargo | starts the unit first that the rest of the build waits for longest |
| Work side by side | `-Zparallel-parsing`, `-Zparallel-metadata`, `-Zearly-collection`, `-Zmetadata-beside-lints`, `-Zcodegen-beside-metadata`, `--jobs-frontend=8` | see [below](#more-work-at-the-same-time) |
| Complete units | `-Zcomplete-units` | every thread translates and compiles units of code, instead of one that translates for all |
| Generic functions by hash | `-Zgeneric-keys` | finds a generic function that another crate has compiled without reading its types |
| Macros ahead | `-Zmacros-ahead` | goes on with the last result of a procedural macro while it runs again, see [below](#macros) |
| Only new results | `-Zincremental-result-files=32` | after an edit, rustc does not write all results of its last build again, see [below](#only-new-results) |
| No cleanup | `-Zfast-exit` | leaves freeing the syntax tree and the global context to the end of the process |
| Cranelift with unwinding | `CARGO_PROFILE_DEV_CODEGEN_BACKEND` | only in dev builds, where a project can still choose LLVM for single packages. The official build of this backend cannot unwind: with it, each panic ends the program. The patch switches unwinding on |
| Huge memory pages | the wrapper | only for crates that were compiled in the same folder before |
| Settings | mold, only line tables as debug information | these work with any compiler ("tuned" in the results) |

Some changes have no flag:

* The hash of a position has the whole column. Upstream takes only 8 bits of it. In Rust 1.100.0, a function that moves by 256 bytes
  in its line looks unchanged to an incremental build, and a panic in it reports the old column.
* The tables for types, names, positions and other interned values are read without a lock (`InternTable`).
* References to items and files of other crates are written by a stable hash.
* What a path stands for is in an array in the order of the syntax tree, not in a hash table.

[docs/results.md](../../docs/results.md) has the numbers. Those of single parts are in the Hyp records (`hyp list`, tag `incremental`) and in the
folders of the experiments.

## How it works

### Skipping libraries that nothing has changed for

Three files belong to the metadata of a crate, `libx.rmeta`:

* `libx.items`: a key and a hash for each item. An item has separate entries for its row in the metadata tables, its body (if
  dependents can see it, as for generic and inline functions), the names in a module, all together and one by one, and the impls
  for each pair of type and trait. There are also entries for symbols of generic instances.
* `libx.used`: the keys of what this compilation has read in each other crate. rustc reads metadata through one function, which
  now marks the item. A name that was looked up and not found counts as well.
* `libx.symbols`: the undefined symbols in its object files. If a crate no longer has a generic instance that others link to,
  only those that need it are compiled again.

What belongs to no item (dependencies, language items, native libraries) has an entry of its own that all dependents use. The
crate hash (SVH) only says which crate it is, and with which options it was compiled. For its incremental sessions, rustc uses
another hash that covers everything, dependencies included.

Items and files of other crates are written by a stable hash, not by their number, because the numbers change without the items.

Lines and columns only count where dependents can show them: in the bodies that they get, in exported macros, and for
`#[track_caller]` functions.

With incremental compilation, a dependent also depends on everything that earlier sessions read, since it may still use their
results. The list is in the incremental directory.

`-Zstable-impl-numbers`: rustc names an impl by its position in the module. A new impl then gives all later ones in the
module another identity. With the flag, the number comes from the trait and the type of the impl.

#### Together with Headstart

With `cargo -Zheadstart`, crates start on early metadata of their dependencies, before function bodies are checked there. Whether
a library can be left out is only known when all items of its dependencies are. So early metadata is only written in a first
build. After an edit the wrapper turns it off (`-Zearly-metadata-skip`), and dependents wait for the full list. What was read from
early and full metadata is joined.

### Programs: only the linker

A program contains the code of all libraries, so it can never stay as it is. But if nothing that it has read from them has changed,
its own object files and the linker's command would come out the same. With `-Zkeep-link=DIR`, which the wrapper adds, rustc leaves
both in a folder next to the program, and the wrapper runs that command again when the new libraries are complete, in the current
environment, so a new `PATH` gives a new linker. This includes test programs. Each compilation has its own folder, because the rustc of a killed Cargo
can go on and finish after the next one. The object files take space on the disk that they would not need otherwise.

One thing in a library can change the command although the program never reads it: `#[used]` and `#[no_mangle]` items, for example a
static that runs code before `main`. rustc lists them for the linker so that they stay in the program. All of them together
have an entry in `libx.items`, which every program uses.

rustc keeps no command if repeating it could be wrong: on other systems than Linux, with link-time optimization or packed debug information,
if the linker printed something, or if the command names another temporary file. `BRR_LOG` then says "new" each time. If the linker fails or prints
anything when the wrapper runs it, the wrapper calls rustc, whose messages are the normal ones.

### Huge pages after an edit

The wrapper asks for huge memory pages for each crate that was compiled in the same build folder before. That saves 5% to 15% of the time
after an edit in one library ([data](../suite/results/again.jsonl)), and needs about a tenth more memory. In a full build, many compilers at once would
look for free blocks of 2 MB, so there it does not ask. We found no slowdown of full builds, but a few percent are not excluded
([data](../suite/results/full.jsonl)).

This needs a rustc with jemalloc, which the test build is not, and a kernel that gives huge pages to programs that ask
(`madvise` or `always` in `/sys/kernel/mm/transparent_hugepage/enabled`; it was `madvise` here). The wrapper sets `MALLOC_CONF` for that, and
leaves it alone if it is set already. So `MALLOC_CONF= brr build` switches it off. The linker inherits the variable, and so do programs that
macros start.

In builds of tests, it is the other way round for the linker. mold asks for huge pages for all of its memory. After an edit, many linkers run at once and
little else, and the kernel throws files out of memory to make free blocks. So the wrapper sets `MIMALLOC_ALLOW_THP=0` for compilations with `--test`, unless you have
set it. With huge pages, the median build of all tests after an edit took 9.9 s in ruff and 12.3 s in uv, and without them 7.2 s and 3.7 s
([data](../suite/results/linkers-pages.jsonl), 6 builds each).
A single linker is up to 7% faster with huge pages, so nothing changes for programs ([data](../suite/results/parts.jsonl)).

### More work at the same time

All of these need several frontend threads.

* `-Zparallel-parsing` reads and parses the files of modules on all threads, while the compiler still waits for the first one. A quick scan finds
  each `mod x;`. The compiler takes a parsed file only if it asks for exactly this one next, so that all positions are the usual ones, and if it had no
  message for it. Otherwise it parses the file as usual. After an edit in a function, a build of ruff takes 6% less time (8 of 8 rounds), and nothing
  certain changes in rust-analyzer, uv and ripgrep ([data](../suite/results/ahead-parsing.jsonl)).
* `-Zparallel-metadata` writes the metadata while code is generated.
* `-Zcodegen-beside-metadata` does not wait for the metadata when the checks and lints are done, but generates code already.
  Edits in a function of a large library gain most: 9% less time in rust-analyzer, 3% in ruff, nothing in uv, whose first edit after a full build gets
  3% slower ([data](../suite/results/beside.jsonl)).
* `-Zearly-collection` collects the functions to generate, and places them into units, while lints run. It starts only when types
  and borrows are checked without an error.
* `-Zmetadata-beside-lints` encodes the metadata while lints run. Nobody sees it before they are done, and not at all if one of
  them is an error.
* **All job slots go back to Cargo.** With several frontend threads, rustc sometimes ends with a job slot that it has just received. This slot is then missing for the rest of
  the build. The official nightly with 8 threads does that too: after a full build, 3 of 19 slots were gone in ripgrep and 2 in uv, none in ruff and rust-analyzer. With
  `rustc-brr`, none were gone in any of the four ([one build each](../suite/results/slots-lost.txt)).
* `-Zcomplete-units`: [candidates/cranelift](../cranelift/README.md#one-thread-holds-up-the-others) explains it.

### Generic functions by hash

With `-Zgeneric-keys`, each crate saves a 128-bit hash for each generic function that it has compiled. A later crate looks
for the hash, instead of reading the types of all these functions. In uv, the first build after a full one takes 12% less time, and later
edits 5% to 7% less. In rust-analyzer it saves 0% to 3%. Full builds may gain 2% to 5%, but not in every round
([full builds](../suite/results/keys.jsonl), [edits](../suite/results/keys-edits.jsonl)).

### Only new results

An incremental build remembers results, such as the types in each function, in one file (`query-cache.bin`): 104 MB for the largest library
of ruff. rustc writes this file anew after each edit. For that, it reads and decodes also those results that it did not need, only to write
them again.

With `-Zincremental-result-files=32`, it writes only new results, into another file, with a list of all results that still hold and where they are.
The older files stay as they are. They move along to the next session as hard links. When there are 32 files, or when the added ones have
half the size of the first, the next build writes all results into one file again. So one build in a while takes as long as it did without this. Until then the
result files need more room: usually up to half as much again, but after an edit that changes most of a crate up to about 2.5 times as much.

* A result refers to types, names, files and macros by their position in its own file. So each file keeps its own tables for these.
* rustc also checks the hash of some results that it reads. It no longer does this for results that nobody needs.
* Without hard links on the file system, it writes everything, as before.
* If one of the older files is missing or has another length, as after a cleanup by age, the compiler starts without the state of the last build.

After an edit in a function, this saves 13% of the build in ruff and 12% in rust-analyzer. In uv and ripgrep, nothing is certain ([data](../suite/results/files.jsonl)).

### Macros

With `-Zmacros-ahead`, the compiler does not wait for a procedural macro that got the same input in the last build. It goes on with what
the macro returned then. Meanwhile the macro runs again on another thread, and the two results are compared. If they differ, the compiler
starts again and runs all macros first, as usual. No message, no metadata and no code leaves it before the comparison.
So whenever a crate is compiled, it is made from what its macros return now, also if they read files or the clock, count, or
collect what other macros have seen. (When a crate is not compiled at all, its macros do not run. See [Limits](#limits).)

* The macros of a crate run in the usual order and on one thread. No work goes away, the rest only starts earlier.
* The compiler still waits for a macro if its input has changed, or if it does more than return tokens: messages, files and variables for Cargo
  to watch, `expand_expr`, `proc_macro::quote!`, text with `r#`, `k#` or letters outside of ASCII. After the first message, it waits for all macros that follow.
* It also waits before it reads a source file (`include_str!`, `mod x;` in the output of a macro), because a macro may just write that file.
* Starting again costs the time up to there. It happens once for each macro and crate, because a file in the incremental directory
  remembers which macros do not always return the same. The compiler waits for these from then on.
* If `env!` reads an environment variable that a macro sets, if a macro leaves the compiler in another folder, or if a macro prints positions with `{:?}`, nothing runs ahead in this crate from then on, because
  the result depends on the order. When a macro starts to print positions, messages from before can appear twice, once.
* What a macro does outside of the compiler happens twice if the compiler starts again, such as `eprintln!` or a line that it adds to a file.
* It does nothing with one frontend thread, outside of Linux, or where `unshare(CLONE_FS)` is not allowed, as in Docker with its default settings. The
  thread needs this for a current folder of its own.
* `-Zincremental-info` says how many macros ran ahead, how many the compiler waited for, and what made it start again.

After an edit in a function, a build of ruff takes 22% less time, and after a new public function 13% less (8 of 8 rounds each). ruff_linter uses many macros. In
rust-analyzer, uv and ripgrep, nothing certain changes ([data](../suite/results/ahead-parsing.jsonl)). Neither does a full build: the medians of four rounds differ
by at most 2%, in both directions ([data](../suite/results/ahead-parsing-clean.jsonl)).

This replaces a list of macros that you had to vouch for (`BRR_MACROS`), and a first attempt to find out by itself which macros only look
at their input (H-4e56ea80). Upstream's `-Zcache-proc-macros` trusts all derives and gives wrong results after some edits (H-04396444).

### The order of the work

Cargo starts the unit first from which the longest path leads to the end of the build. It takes the times from earlier builds, also of other projects, and
guesses if it has none. [candidates/critical-path](../critical-path/README.md) has the details and results.

### What always goes to rustc

Build scripts, procedural macros, crates with other crate types than `lib`, `rlib` and `bin`, and programs in `cargo check`. Also every crate after its build
script ran, or when the wrapper lacks one of the files. A crate that depends on a procedural macro is compiled again if the
file of the macro has changed.

## Tests

* `hashes.py RUSTC`: changes a small library in many ways, compiles dependents against it, and checks which of them would have to
  be compiled again. `-k` names the items that changed, `-u` lists what each dependent has read. `-e` makes dependents read early metadata first.
* `edits.py RUSTC CARGO WRAPPER`: a chain of crates that take over code from each other. After each edit, the output of the program
  (values, positions of panics, backtraces with lines) and the warnings have to be those of a build from nothing.
* `holes.py RUSTC CARGO WRAPPER`: histories that `edits.py` does not have, and that failed once: a build that fails between two
  edits, files or expansions that change their order, and builds where dependents start from early metadata. Those that start with
  `link:` are about programs that are only linked again (`ONLY=link:` runs them alone). It fails if no program was.
* `ends.py RUSTC FLAGS`: crates with errors, warnings or a crash, and a link that fails. Messages, exit code and files have to be those
  of a build without the flags, also with all threads on one core. The same source has to give the same metadata each time.
* `ahead.py RUSTC CARGO`: macros that count, collect, read files, warn, panic, or never return the same. After each edit, the program and the messages have to
  be those of a build from nothing. It also counts how often the compiler starts again, and whether it gives back the job slots that it had from Cargo.
* `histories.py RUSTC`: long chains of edits, errors, killed builds and copied folders in one incremental folder. After each step, the program and the messages have to be those of a build from nothing.
* `modules.py RUSTC`: random trees of module files, with all that a quick scan could get wrong, and with errors. With `-Zparallel-parsing`, messages, their
  order, the expanded program, the syntax tree and the positions that a macro sees have to stay the same.
* `slots.py RUSTC`: many short compilations with only a few job slots. Each has to end, and to return all slots.
* `links.py OLD NEW`: two compilers have to give the linker the same command and the same lists of symbols.
* `commits.py BRR REPOSITORY PACKAGE PROGRAM -- ARGUMENTS`: builds a program after each commit of a clone, always on top of the last build. Every ten commits, it has to print
  the same, with the same warnings, as one from nothing.
* `commands.py OUT`: runs `brr` with `run`, `test` with doc tests, `doc`, `check`, `--release` and `--target`, with both backends. It also checks that a new version of
  rustc-brr uses nothing that the old one has compiled.
* `killed.py WRAPPER`: Cargo is killed while rustc works, and the next one compiles what rustc had read. The old result must not be kept.
  The same for a program that is linked again later, also with another linker in `PATH`.
* `order.py CARGO RUSTC`: a project whose slow build script nobody but the program needs. With times, that script has to start among the first two. The
  result has to stay the same without times, with a damaged file, with one that cannot be written, and with two builds at once.
* [equal.py](../suite/equal.py) `PROJECT rustc-brr N`: after each of N real commits, all machine code has to be that of a build from nothing.
  [equal_test.py](../suite/equal_test.py) checks that it notices a single changed byte.
* [works.py](../suite/works.py): the programs that it builds do the same work as those of the official compiler.

`tests.sh` runs all but `links.py`, `commits.py` and the last two, with the flags of `brr`, with Headstart's Cargo and with an ordinary one, and for linking also with LLVM.

## Tried and dropped

Linking while the incremental state is saved, and more codegen units in incremental builds were not
faster (H-de9378ef and H-e3f2928f, H-b4c8667d). Computing the live symbols before the dead-code check of the modules frees threads that
wait for them, but a check did not get faster (H-f5e39b54). The code of these is not in the patch.

BOLT, which orders the code of the finished compiler anew, made a check only 1% faster (H-284bbe36), and optimized procedural macros
(`profile.dev.build-override`) made a clean build take 17% longer (H-70c1b941).

## Limits

* If a crate fails, some errors differ from those of rustc without the flags: `-Zearly-collection` and `-Zmetadata-beside-lints` can add
  errors that rustc only finds when it generates code. `#[expect(...)]` for a lint that comes from there depends on which thread is first.
* `brr` sets `RUSTFLAGS`. Cargo then ignores flags in `.cargo/config.toml`, as it always does, without a message. If your project needs some, such as
  `--cfg` options, put them into `RUSTFLAGS`, which `brr` keeps. Your own `--jobs-frontend=N` replaces the 8 threads of `brr`.
* `brr` also takes the place of `rust-toolchain.toml`, of your own `RUSTC_WRAPPER` (such as sccache), and of `debug` in `[profile.dev]`. For full debug information, set
  `CARGO_PROFILE_DEV_DEBUG=full`.
* **Cranelift does not know all processor instructions of `std::arch`.** It puts a trap in their place, so the program ends when it gets there, and only warns during the
  build. Cargo hides warnings from dependencies. It also cannot do link-time optimization. `BRR_BACKEND=llvm` has neither problem.
* `brr clippy` does not work, because Clippy has a compiler of its own. Use `cargo clippy`, best with another target directory.
* **Edits in the program itself take a little longer than they could**, 8% to 9% in ripgrep and uv (3 rounds): what the program has used
  is written down for the next build.
* rustc no longer notices by itself when crates do not fit together, because the crate hash covers less. The wrapper has to be
  used whenever the flag is.
* **A macro that reads a file and tells nobody:** Cargo compiles a crate again after a change in any dependency, and that happens to
  pick up the file. The wrapper leaves this compilation out, so the old content can stay longer. The same goes for a C library
  that no build script of Cargo made. Macros that name the file (`include_str!`, `tracked::path`) are fine, and so are build scripts.
* A library that was left out can have its own copy of a generic function that a build from nothing would take from another
  crate. The code is the same. `equal.py` counts these cases: up to 6 among half a million functions and constants after 8 commits of uv, and none in the other
  projects ([log](../suite/results/equal-final.txt)).
* The wrapper keeps nothing if `librustc_driver` is not in `../lib` of the compiler, as with a script or the proxy of rustup in its place.
* If lines move in a file, dependents that use generic or inline functions from there are compiled again, because their debug
  information contains these lines.
* A library with a warning that quotes the source of another crate is compiled again whenever that file changes.
* Debug information of a dependent can contain an old checksum of a source file of another crate. Only DWARF 5 has these.
* **Two builds of the same source do not always give the same bytes.** With several threads, the metadata of crates with `async fn`, async methods in traits, or `impl Trait` with
  lifetimes differs a little from build to build, and messages of the type checker come in any order. rustc does this with `--jobs-frontend` alone, too.
* The wrapper recognizes the compiler by the time and size of its files.
* Not tested: dylibs, Windows, macOS, link-time optimization, unstable language features.
