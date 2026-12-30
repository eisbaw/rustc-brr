# rustc-brr: the candidate

This folder is the whole compiler that the [main README](../../README.md) talks about: one patch for rustc, one for Cargo, a wrapper that Cargo calls
instead of the compiler, one command that puts them together, and the tests. The other folders in [candidates](..) are experiments. What helped
there has moved here.

| File | What it is |
| --- | --- |
| [brr](brr) | the command to use. All flags for a build are set here, and the benchmark runs exactly this |
| [rustc.patch](rustc.patch) | for the rustc of Headstart |
| [cargo.patch](cargo.patch) | for the Cargo of Headstart: `-Zcritical-path`, `-Zearly-start`, `-Zscript-slots`, `-Zmemory-pool` |
| [wrapper.rs](wrapper.rs) | decides for each crate if it has to be compiled, and links programs again |
| [cc.rs](cc.rs) | stands before the C compiler of build scripts |
| [build.sh](build.sh) | builds all of it. It calls [optimized.sh](optimized.sh) and [train.sh](train.sh), which build the compiler with profiles |
| [tests](tests) | `tests.sh OUT CARGO` runs nearly all of them |

[Headstart](https://github.com/PowderworksCode/headstart) and [Cranelift](https://cranelift.dev) are not our work. Headstart lets crates start before
their dependencies are finished. Cranelift generates code faster than LLVM, and programs that run slower.

## Build and use

1. Check out Headstart at the commit that `build.sh` names, and run its `scripts/setup.sh`.
2. `build.sh HEADSTART OUT WORK` needs about 35 minutes on 20 cores. Without `WORK`, it makes a slow test build. `OUT` is a complete copy, and an old one is
   only replaced when the new one is ready. After an update, `brr` compiles everything again, also in old target directories.
   `OUT` also works in a Docker container with the default restrictions, if its glibc is as new as that of the machine that built it. Macros do not run ahead there.

```sh
OUT/brr build          # or check, test, run, doc, but not clippy. The linker mold has to be in PATH
```

`brr` sets everything else. `--release` works as well, but uses LLVM and gains less, and we have not measured it. These variables change what `brr` does:

| Variable | Effect |
| --- | --- |
| `BRR_BACKEND=llvm` | LLVM instead of Cranelift in dev builds, too: faster programs, slower builds. The first build after switching compiles everything again |
| `BRR_CC_DIR=` (empty) | build scripts call the C compiler directly |
| `BRR_POOL=` (empty) | the compilers of a full build do not share memory |
| `BRR_LOG=FILE` | says for each library and program why it was compiled, or "same" if it was left out or only linked |

If something seems wrong, delete the target directory. Outside of it, there is only a file with the times of earlier builds
(`$CARGO_HOME/.unit-times`), which can only change the order of the work.

## What is in it

| Part | Flag | What it does |
| --- | --- | --- |
| Skipping | `-Zinterface-hash`, `-Zstable-impl-numbers`, the wrapper | leaves out libraries for which nothing has changed that they had used |
| Only linking | the wrapper, with `-Zkeep-link` | does the same for programs, which are then only linked again |
| Early start | Headstart's `-Zheadstart` | crates start on early metadata of their dependencies |
| Before the plan | `-Zearly-start` of Cargo | after an edit, rustc starts while Cargo still reads manifests and looks for changes, see [below](#before-the-plan) |
| Longest path first | `-Zcritical-path` of Cargo | starts the unit first that the rest of the build waits for longest |
| Work side by side | `-Zparallel-parsing`, `-Zparallel-metadata`, `-Zearly-visibilities`, `-Zearly-collection`, `-Zmetadata-beside-lints`, `-Zcodegen-beside-metadata`, `--jobs-frontend=8` | see [below](#more-work-at-the-same-time) |
| Complete units | `-Zcomplete-units` | every thread translates and compiles units of code, instead of one that translates for all |
| Same functions once | none | Cranelift takes the machine code of an earlier function if only names differ, see [below](#functions-that-differ-only-in-names) |
| Generic functions by hash | `-Zgeneric-keys` | finds a generic function that another crate has compiled without reading its types |
| Macros ahead | `-Zmacros-ahead` | goes on with the last result of a procedural macro while it runs again, see [below](#macros) |
| Only new results | `-Zincremental-result-files=32` | after an edit, rustc does not write all results of its last build again, see [below](#only-new-results) |
| No cleanup | `-Zfast-exit` | leaves freeing the syntax tree and the global context to the end of the process |
| Less for the linker | `-Zlink-all-sections` | programs of incremental builds keep code that nothing uses, and get a random build ID, see [below](#less-for-the-linker) |
| C code | the program `brr-cc` | compiles the C code of dependencies with less effort, and equal files once, see [below](#c-code-of-dependencies) |
| Slots for build scripts | `-Zscript-slots` of Cargo | Cargo waits in line for the job slots of a build script, see [below](#c-code-of-dependencies) |
| No C libraries that nobody uses | `cargo.patch`, with `-Zheadstart` | an outside crate that is a Rust and a C library is only built as a Rust library, see [below](#outside-crates-that-are-also-c-libraries) |
| Shorter ends | `cargo.patch` | Cargo does less after the last program, see [below](#the-end-of-a-build) |
| Cranelift with unwinding | `CARGO_PROFILE_DEV_CODEGEN_BACKEND` | only in dev builds, where a project can still choose LLVM for single packages. The official build of this backend cannot unwind: with it, each panic ends the program. The patch switches unwinding on |
| Huge memory pages | the wrapper, and a thread in rustc | only for crates that were compiled in the same folder before, and while the kernel has free ones, see [below](#huge-pages) |
| Memory for the next compiler | `-Zmemory-pool` of Cargo | in full builds, a compiler takes over the huge pages of one that has ended, see [below](#memory-for-the-next-compiler) |
| Cargo's own build | `cargo.patch` | link-time optimization, and mimalloc as allocator |
| Settings | mold, only line tables as debug information | these work with any compiler ("tuned" in the results) |

Some changes have no flag:

* The hash of a position has the whole column. Upstream takes only 8 bits of it. In Rust 1.100.0, a function that moves by 256 bytes
  in its line looks unchanged to an incremental build, and a panic in it reports the old column.
* The tables for types, names, positions and other interned values are read without a lock (`InternTable`).
* References to items and files of other crates are written by a stable hash.
* Results of queries are looked up without a lock, and with one cache miss instead of two.
* Some questions never reach the trait solver, because the answer can be read off the types: which impl a call in generic code goes to if only one
  can fit, whether a simple type is `Copy`, whether a type is well-formed, and whether a conversion could turn it into a trait object or a slice. A test build of the compiler asked the solver as well, in whole builds of ruff, uv and rust-analyzer:
  the answers were always the same.
* Lints that look at MIR do not run for dependencies, where nobody would see them.
* What a path stands for is in an array in the order of the syntax tree, not in a hash table.
* With Cranelift, casts from floating point to `i128` and `u128` give the nearest limit of the type if the value does not fit, and 0 for NaN, as Rust requires. rustc's Cranelift backend leaves that to a function that the program is linked with.
  With mold, that is the one of `libgcc_s`, which does not do it: `f64::INFINITY as i128` was -1 on 64-bit Arm and 0 on x86-64. A test of rust-analyzer failed because of this.
* No thread that can end soon is detached. glibc can free the memory of a thread that ends while `pthread_detach` still reads it
  ([BZ 19951](https://sourceware.org/bugzilla/show_bug.cgi?id=19951)). rustc detaches a thread for each unit, and here it crashed once in some hundred runs of a test. They are joined now.
* With Cranelift, a program without `std` can bring its own `eh_personality`, with any signature, and crates can be compiled for targets on which this backend cannot
  unwind (all but ELF on x86_64 and aarch64). Both ended in a panic of the compiler, because our build of the backend always unwinds.
  If a crate names the function `rust_eh_personality` without the lang item, gives it another signature and also calls it, the build can end with an error about that signature. With the lang item, it works.
  The same goes for a crate that declares `rust_eh_personality` or `_Unwind_Resume` with a wrong signature, or has a static with such a name. LLVM accepts that.
* With Cranelift, the pointer to the function that unwinds (`DW.ref.rust_eh_personality`) is a hidden symbol in a group, as with LLVM. A program then has it once,
  not once for each object file, and a linker that patches programs in place can keep it.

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

With `cargo check`, programs are left out in the same way as libraries: a program that uses nothing of what has changed is not checked again.

`-Zstable-impl-numbers`: rustc names an impl by its position in the module. A new impl then gives all later ones in the
module another identity. With the flag, the number comes from the trait and the type of the impl.

#### The time of a file is not its content

Cargo compares times. After `git checkout` of another branch and back, it calls the compiler for all files that differ between the two, and for all that depends on
them. The wrapper compares the times first. If only the time of a source has changed, it reads the file and compares a hash of its content.

It also keeps the results of the last two compilations of each crate, not only of the last one: metadata, code and what they were made from. If the older one fits, it
is put in place again. So an edit that is undone, or a branch that was built just before, needs no compiler. This takes space in the target folder.
Results are hard links, so one that is still in place takes nothing extra.

A crate that was put in place again has a new time, or Cargo would compile everything above it each time. So the wrapper recognizes a macro (whose
metadata does not say what it does) by when the file was made, its number and its size. rustc does the same when it decides whether
[macros can run ahead](#macros).

#### Together with Headstart

With `cargo -Zheadstart`, crates start on early metadata of their dependencies, before function bodies are checked there. Whether
a library can be left out is only known when all items of its dependencies are. So early metadata is only written in a first
build. After an edit the wrapper turns it off (`-Zearly-metadata-skip`), and dependents wait for the full list. What was read from
early and full metadata is joined.

### Programs: only the linker

A program contains the code of all libraries, so it can never stay as it is. But if nothing that it has read from them has changed,
its own object files and the linker's command would come out the same. If no library was written again either, the program is already right. With `-Zkeep-link=DIR`, which the wrapper adds, rustc leaves
both in a folder next to the program, and the wrapper runs that command again when the new libraries are complete, in the current
environment, so a new `PATH` gives a new linker. This includes test programs. Each compilation has its own folder. The object files take space on the disk that they would not need otherwise.
rustc already links from this folder the first time, so the wrapper repeats the same command, word for word, and nothing has to be moved. It also
leaves the program the time that the linker gave it. Some linkers, such as Bald, patch their last output, and only do that if both are unchanged. After an edit in the program itself, the
folder and the object files have new names, but in the way that rustc always changes them (`rustcXXXXXX`), which Bald knows.

One thing in a library can change the command although the program never reads it: `#[used]` and `#[no_mangle]` items, for example a
static that runs code before `main`. rustc lists them for the linker so that they stay in the program. All of them together
have an entry in `libx.items`, which every program uses.

With `-Zkeep-library=FILE`, rustc itself makes the hard link to a finished library that the wrapper keeps for later. The wrapper used to do that after rustc had
ended. A linker may already read the library then, and a new link changes the time of its inode, so a linker that remembers its inputs took it for changed.

rustc keeps no command if repeating it could be wrong: on other systems than Linux, with link-time optimization or packed debug information,
if the object files stay where they are and have the same names the next time (`-Csave-temps` or `-Csplit-debuginfo=unpacked`, both without incremental compilation), if the linker printed something, or if the command names another temporary file. `BRR_LOG` then says "new" each time. If the linker fails or prints
anything when the wrapper runs it, the wrapper calls rustc, whose messages are the normal ones.

#### Less for the linker

rustc asks the linker to leave out all sections that nothing uses, and `cc` often asks for a build ID, for which the linker hashes the
whole program. For a program that is linked after each edit, both cost more than they give. With `-Zlink-all-sections`, rustc passes
`--no-gc-sections` and `--build-id=uuid` instead, but only for programs, only with incremental compilation, and only if `-Clink-dead-code`
is not set. Such programs are 4% to 12% larger. Release builds stay as they are.

* Code that nothing uses can call a function that does not exist. Such a program can only be linked without that code. If the linker fails,
  rustc calls it again as usual, and only the message of the second try counts. The wrapper keeps the command that worked.
* The build ID is another one each time, even if nothing has changed. If you compare programs by it, pass `-Clink-arg=-Wl,--build-id=sha1`.

#### Another linker

`brr` asks for `mold`, so any program with this name in `PATH` is used. If the flags of your project name another linker (`-Clink-arg=-fuse-ld=lld`), that one is used, which can be slower. [Bald](https://github.com/kevinheavey/bald) 1.1.0 does not link everything again after an edit, but patches the last program. In uv, an edit inside a
function then takes 19% less time (12 of 12 rounds). In ruff, rust-analyzer and ripgrep, nothing certain changes ([data](../suite/results/links-body.jsonl)). An edit in the program itself takes 20% less time in ruff
(12 of 12 rounds), but 22% more in uv (11 of 12), and nothing certain changes in the other two ([data](../suite/results/links-top.jsonl)). So we stay with mold. The tests for edits, histories and foreign files pass with Bald as
well. What to know:

* Bald leaves room in the program for later patches, so programs get larger: a tiny one has 10 MB and not 3.5, of which 4 are used on the disk.
* The first link after `cargo clean` prepares nothing, and the second one links everything again. Patches begin with the third.
* On NixOS, Bald only patches with `BALD_INCREMENTAL=1`. It takes a build with optimization for one that is not worth patching, and the gcc of NixOS always adds `-O2`.
* We have not measured full builds, tests, and first edits with it.

#### If only Cargo is killed

Cargo locks the target folder, but this lock ends with Cargo. After Ctrl-C, the compilers end as well. If only Cargo is killed, as by `kill -9`, its rustc goes on, and the next Cargo starts another one
for the same crate. Without incremental compilation (as with `--release`), both write object files with the same names. The official Cargo can then leave a program with the code of the older one until the next build. With
kept object files, it would have stayed until the program itself changes. So the wrapper has a lock for each crate that it handles, which rustc and the linker inherit. The next compilation waits until the older one has really ended. If that
takes more than a second, a message says so. Without a terminal, Cargo repeats this message in later builds, until the crate is compiled again.

### Huge pages

For each crate that was compiled in the same build folder before, the wrapper asks for huge memory pages of 2 MB. rustc then has to look up fewer addresses, and builds after an edit take
less time. But when a machine has run for long, there are often few free blocks of this size left. The kernel then moves other memory around to make new ones, mostly in vain, for nearly
each page that the compiler uses for the first time.

So a thread in rustc looks every 10 ms how many free blocks there are. When fewer than 64 are left, or if it cannot find out, it turns huge pages off for this process. What is in huge
pages stays there. On a machine with several memory nodes, the one with the fewest counts. The linker, and programs that macros start, inherit this. Our versions until 2026-12-27
asked for huge pages without this limit. After an edit in a function,
huge pages with this limit save 14% in rust-analyzer, 13% in ruff and 5% in uv, and nothing certain in ripgrep ([data](../suite/results/huge-body.jsonl), medians of 12). When the
machine had few free blocks (400 to 850 before a build), an edit in ruff took 26% less time with the limit than without it, and nothing certain changed in rust-analyzer and uv ([data](../suite/results/huge-until.jsonl), measured with the limit in a library of its own, before it was in rustc).

In full builds, the wrapper does not ask. Without the limit, a full build of ruff took nearly twice as long with huge pages, and with it, they gained nothing certain: builds
took 3.8% more in rust-analyzer, 1.8% more in uv, 0.1% less in ruff and 3.7% less in ripgrep ([data](../suite/results/huge-clean.jsonl), medians of 8, and 16 in uv).
An earlier series had shown 6% to 7% less in rust-analyzer and ripgrep ([data](../suite/results/huge-until-clean.jsonl)). That did not come back, and we do not know why.

You can see the number of free blocks in `/proc/buddyinfo`, in the line of the zone `Normal`: the tenth number and those after it count, each for blocks twice as large as the one before.

This needs a rustc with jemalloc, which the test build is not, and a kernel that gives huge pages to programs that ask
(`madvise` or `always` in `/sys/kernel/mm/transparent_hugepage/enabled`; it was `madvise` here). The wrapper sets `MALLOC_CONF` for that, and
leaves it alone if it is set already. So `MALLOC_CONF= brr build` switches it off. The linker inherits the variable, and so do programs that
macros start.

In builds of tests, it is the other way round for the linker. mold asks for huge pages for all of its memory. After an edit, many linkers run at once and
little else, and the kernel throws files out of memory to make free blocks. So the wrapper sets `MIMALLOC_ALLOW_THP=0` for compilations with `--test`, unless you have
set it. With huge pages, building all tests after an edit took 1.4 times as long in ruff and 3.3 times in uv, with an earlier version
([data](../suite/results/linkers-pages.jsonl), 6 builds each). With the settings of "tuned", the official compiler has fewer linkers at the same moment, and there it gives less:
11% less time in uv, in 7 of 8 rounds, and nothing certain in ruff and ripgrep ([uv, on 2026-12-29](../suite/results/uv-tests.jsonl), [ruff and ripgrep](../suite/results/brr-tests.jsonl)).
A single linker is up to 7% faster with huge pages, so nothing changes for programs ([data](../suite/results/parts.jsonl)).

### Memory for the next compiler

A full build starts hundreds of compilers. The kernel gives each of them fresh memory in pages of 4 KB, clears every one, and takes them all back at the end.
15% to 21% of the processor time of full builds went to the kernel in the three larger projects, and the pool saves a third to a half of that ([one build each](../suite/results/kernel-programs.txt)).

With `-Zmemory-pool`, Cargo makes a file that only exists in memory (`memfd_create`), and tells its compilers where it is. jemalloc in rustc takes its memory from there in pieces of 8 MB, in
huge pages of 2 MB. When a compiler ends, or is killed, the kernel removes its locks from the file (`fcntl`), and the next compiler takes the pieces over as they are: the pages are there already. They still hold
what the last compiler wrote. jemalloc is told so, and clears what has to be empty.

* Pages of 4 KB in such a file are slower than no pool at all, so a compiler only takes pieces that are in huge pages already, or for which the kernel can probably give some. If it has fewer than 64 free ones left, or at least 16 attempts to get one
  have failed and no more than that worked, new memory comes from the kernel as always.
* The pool has at most 4 GB, and at most a quarter of the memory that is available, also within the limit of a container. If that is less than 512 MB, there is none. It only grows as far as compilers need it at the same moment. 8 GB made builds hardly faster. All of it goes back at the end of the build.
  There is none with `ulimit -v`, with a `ulimit -f` that is too small, or if the kernel only promises memory that it has (`vm.overcommit_memory=2`).
* If a macro calls `fork` and goes on in both processes, each needs its own memory. So before that, rustc turns what it sees of the file into a private view, and takes no more from it.
* Only builds that compile more than two units for each job slot for the first time get one. After an edit, few compilers run, each piece would be used about once, and
  making huge pages takes time: with a pool, checks after an edit took 9% longer in ruff, 5% in rust-analyzer and 4% in uv ([data](../suite/results/build-after.jsonl)).
* The files that rustc writes are the same as without it. Programs that Cargo starts, build scripts, `cargo run` and `cargo test`, hear nothing of it.

With it, full builds take 13% less time in ripgrep and 9% in rust-analyzer and uv. In ruff, it was 4% less, but only in 9 of 12 rounds. Nothing certain changes for builds and checks after an edit, which have no pool ([data](../suite/results/build-release.jsonl), medians of 12).

### More work at the same time

All of these need several frontend threads.

* `-Zparallel-parsing` reads and parses the files of modules on all threads, while the compiler still waits for the first one. A quick scan finds
  each `mod x;`. The compiler takes a parsed file only if it asks for exactly this one next, so that all positions are the usual ones, and if it had no
  message for it. Otherwise it parses the file as usual. After an edit in a function, a build of ruff takes 6% less time (8 of 8 rounds), and nothing
  certain changes in rust-analyzer, uv and ripgrep ([data](../suite/results/ahead-parsing.jsonl)).
* `-Zparallel-metadata` writes the metadata while code is generated.
* `-Zearly-visibilities` finds out which items other crates can reach, and which bodies they need, while bodies are checked. Lints, metadata and code
  generation all wait for that. What needs optimized bodies does not start early if a dependency only has early metadata.
  A build after an edit in a function takes 5% less time in ruff and uv (12 and 11 of 12 rounds), and nothing certain changes in rust-analyzer and
  ripgrep ([data](../suite/results/next-parts.jsonl)).
* `-Zcodegen-beside-metadata` does not wait for the metadata when the checks and lints are done, but generates code already.
  Edits in a function of a large library gain most: 9% less time in rust-analyzer, 3% in ruff, nothing in uv, whose first edit after a full build gets
  3% slower ([data](../suite/results/beside.jsonl)).
* `-Zearly-collection` collects the functions to generate, and places them into units, while lints run. It starts only when types
  and borrows are checked without an error. The functions are found by all threads that have nothing else to do: a thread goes into depth, as before, and
  gives away a part of its oldest open branch when another one waits. The thread that would wait for the result takes part in that.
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

### Functions that differ only in names

Generic code for different types is often the same: the types have the same layout, and only the functions that it calls have other names. Cranelift keeps the names apart from
the rest of its input. So a hash of that rest finds an earlier function with the same machine code, and only the names have to be put in. This works within one crate, for all its threads,
and keeps nothing for later. `CG_CLIF_SAME_CODE=off` switches it off. With `CG_CLIF_SAME_CODE=check`, each function is compiled all the same, and rustc stops if the code differs.

It saves about 3% of the processor time of full builds of rust-analyzer and ruff. That they take less time is not certain
([data](../suite/results/build-next.jsonl), 12 rounds, H-cf7a6467). The code of all functions stays in memory until
rustc ends, which raises its peak by 3 to 5% in four large crates of ruff and uv ([data](../suite/results/same-memory.txt), 3 runs each).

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
* If `env!` reads an environment variable that a macro sets, if a macro leaves the compiler in another folder, or if a macro prints the position of something that a macro made with `{:?}`, nothing runs ahead in this crate from then on, because
  the result depends on the order. When a macro starts to do the last, messages from before can appear twice, once.
* Positions in source files do not hold anything back. With this flag, `{:?}` prints them as if only the files of this crate were there, so the numbers are the same in each order, but
  not those of the official compiler. The macros of salsa print such positions.
* What a macro does outside of the compiler happens twice if the compiler starts again, such as `eprintln!` or a line that it adds to a file.
* It does nothing with one frontend thread, outside of Linux, or where `unshare(CLONE_FS)` is not allowed, as in Docker with its default settings. The
  thread needs this for a current folder of its own.
* `-Zincremental-info` says how many macros ran ahead, how many the compiler waited for, and what made it start again.

After an edit in a function, a build of ruff takes 22% less time, and after a new public function 13% less (8 of 8 rounds each). ruff_linter uses many macros. In
rust-analyzer, uv and ripgrep, nothing certain changes ([data](../suite/results/ahead-parsing.jsonl)). Neither does a full build: the medians of four rounds differ
by at most 2%, in both directions ([data](../suite/results/ahead-parsing-clean.jsonl)).

Until 2026-12-29, positions in source files held everything back, too, so nothing ran ahead in the crates of rust-analyzer that use salsa. Since they no longer do, edits there take
6% to 9% less time, and `cargo check` after an edit 14% less (12 of 12 rounds each). In ruff, uv and ripgrep, nothing certain changed ([data](../suite/results/build-next.jsonl), H-e01b2c16).

This replaces a list of macros that you had to vouch for (`BRR_MACROS`), and a first attempt to find out by itself which macros only look
at their input (H-4e56ea80). Upstream's `-Zcache-proc-macros` trusts all derives and gives wrong results after some edits (H-04396444).

### Before the plan

Before Cargo starts a compiler, it reads all manifests, resolves the versions and looks at the files of every crate. While you work on one crate, the answer is
nearly always the one of last time: the same commands, and one crate has changed. With `-Zearly-start`, Cargo notes the commands of the crates in the workspace. In
the next build it first looks which of their files have changed, and starts rustc for up to four of them, but not for one that depends on
another changed one, or whose build script has to run again. Then it plans the build as always.

A process that was started early only counts if the plan has the same command and environment for this crate, builds nothing again that it depends on, and if no source file
of the last build was changed since. If not, Cargo waits for its end and starts rustc as usual. A file that is new since the last build and is saved again while Cargo plans counts in the
next build, as if you had saved it while rustc runs. After two such processes in a row for a crate, it does not start early there
until that would have been right again. If the arguments, a manifest, the configuration, the toolchain, `PATH` or a variable that begins with `CARGO` or `RUST` has changed, nothing starts early.

After an edit in a function, this saves 15% of the build in uv and 4% in ruff, and nothing certain in rust-analyzer and ripgrep ([data](../suite/results/cargo-early.jsonl), 8 rounds, against the same Cargo
without it, both also built with profile data, which the Cargo of `build.sh` is not). The first edit after a full build of uv took 3.5% longer, and we do not know why yet. In that series, edits in ripgrep's own program took 1.6 times as long: its build script names no files, so it runs after each
edit, and the early process was always in vain. Cargo no longer starts such a crate early.

### The end of a build

After the last program had ended, Cargo still worked for up to 40 ms: for uv, that was 6% of a build after an edit, and 8% of a check.

* The list of sources that rustc writes has canonical paths. Cargo asked for each directory above each file, 14,000 times for ruff. Now it
  asks once for each directory.
* The file `target/debug/PROGRAM.d` lists all sources in order. To sort them, Cargo compared paths part by part. Now it compares bytes.
  It also compares the new text with the old file. The official Cargo compares a sorted list with an unordered one, so it writes the file
  in each build, although its source says that it should not.
* When the last name of an old program is deleted, the kernel gives back its memory: 10 ms for uv. Another thread does that now.
* Cargo freed all packages, units and fingerprints one by one before it ended. Now the kernel takes them back at once. What writes a
  file or holds a lock when it is dropped is still dropped.

### C code of dependencies

In full builds of ruff and uv, C compilers need a sixth to a fifth of the processor time, and the build waits a long time for a build script that calls them.

* `brr-cc` stands before the C compiler in dev builds. It writes no more debug information than the profile asks for in Rust code, compiles C code that forces inlining all over
  with `-Og` instead of `-O0`, which halves the work for jemalloc and lets zstd compress twice as fast, and gives out an object again if a script compiles a file twice with the same flags, or with `-DPIC` added, which hardly any file asks for. That needs `-fPIC`, and otherwise only flags that are known to
  change nothing but the object. If the changed command fails
  or prints anything, the original one runs. All checks of `configure`, CMake and Meson go to the compiler as they are.
* The crate `cc` looks for a free job slot, and if there is none, it sleeps for 0.1 s and longer before it looks again. The threads of rustc wait in line and take each slot
  first, so `cc` often compiled one file after the other. With `-Zscript-slots`, each build script has slots of its own, and Cargo waits in line for more, up to 8. Those that the script does not use go back while it runs. That alone makes full builds of uv and ruff no faster. With up to 20 slots instead of 8, ruff took 4% longer ([data](../suite/results/build-back.jsonl), medians of 12).
* A script that takes at least 1 s, or that has never run and names a C library (`links`), gets its 8 slots at once if the rest of the build waits for it: the path through it has to be at least 90% as long as the longest one that is still open
  (`-Zcritical-path` knows the times). Cargo collects as many slots from the line afterwards. Until it has them, each such script makes up to 8 jobs more than `-j` says. Below `make`, no script gets slots before they are free. Without this, full builds of uv take 12% longer, in all 12 rounds
  ([data](../suite/results/build-back.jsonl)). In the other three projects, nothing certain changes ([data](../suite/results/build-long.jsonl), 10 to 40 rounds). A lower priority for all other compilers gained nothing.

### Outside crates that are also C libraries

Some crates from outside of the workspace are Rust and C libraries at once (`crate-type = ["cdylib", "rlib"]`), mostly for use from Python. Cargo links the C library also if
the crate is only a dependency, and then does not even copy it out of its folder. For that, it has to wait for all crates below, and the crates above have to wait for the whole
crate instead of its interface. Our Cargo only builds the Rust library. If you name the crate with `-p`, need the C library as an artifact, or have the crate in your workspace, it is built as always.

### The order of the work

Cargo starts the unit first from which the longest path leads to the end of the build. It takes the times from earlier builds, also of other projects, and
guesses if it has none. [candidates/critical-path](../critical-path/README.md) has the details and results.

### What always goes to rustc

Build scripts, and crates with other crate types than `lib`, `rlib`, `bin` and `proc-macro`. Also every crate after its build
script ran, or when the wrapper lacks one of the files. A crate that depends on a procedural macro is compiled again if the
macro was compiled again.

## Tests

* `hashes.py RUSTC`: changes a small library in many ways, compiles dependents against it, and checks which of them would have to
  be compiled again. `-k` names the items that changed, `-u` lists what each dependent has read. `-e` makes dependents read early metadata first.
* `edits.py RUSTC CARGO WRAPPER`: a chain of crates that take over code from each other. After each edit, the output of the program
  (values, positions of panics, backtraces with lines) and the warnings have to be those of a build from nothing.
* `holes.py RUSTC CARGO WRAPPER`: histories that `edits.py` does not have, and that failed once: a build that fails between two
  edits, files or expansions that change their order, and builds where dependents start from early metadata. Those that start with
  `link:` are about programs that are only linked again (`ONLY=link:` runs them alone). It fails if no program was. Both this and `edits.py` fail if a program
  comes from another linker than the one in `FLAGS`.
* `ends.py RUSTC FLAGS`: crates with errors, warnings or a crash, and a link that fails. Messages, exit code and files have to be those
  of a build without the flags, also with all threads on one core. The same source has to give the same metadata each time.
* `ahead.py RUSTC CARGO`: macros that count, collect, read files, warn, panic, or never return the same. After each edit, the program and the messages have to
  be those of a build from nothing. It also counts how often the compiler starts again, and whether it gives back the job slots that it had from Cargo.
* `histories.py RUSTC`: long chains of edits, errors, killed builds and copied folders in one incremental folder. After each step, the program and the messages have to be those of a build from nothing.
* `early.py CARGO RUSTC`: two copies of a workspace go through the same steps, one with `-Zearly-start`. Output, messages and what is compiled have to be the same, also if files
  are saved while Cargo plans, if Cargo is killed, and with two at the same time.
* `modules.py RUSTC`: random trees of module files, with all that a quick scan could get wrong, and with errors. With `-Zparallel-parsing`, messages, their
  order, the expanded program, the syntax tree and the positions that a macro sees have to stay the same.
* `mirlints.py RUSTC`: lints that look at MIR still warn wherever somebody sees them, and are left out only where nobody would.
* `library.py CARGO SOURCE [LEVEL...]`: the tests of core, alloc and std, some 6,000, compiled as a dev build at each optimization level. Not part of `tests.sh`, as it needs the source of rustc.
* `realc.py OUT`: jemalloc, aws-lc, zstd, ring and blake3 with their own build scripts, and a program that uses each. Needs their sources in `CARGO_HOME`.
* `ccompiler.py OUT`: a build script that calls C compilers in many ways. A compiler that writes down each call shows what really ran. Better flags and equal files only once
  where that is safe, and the original command everywhere else. Also `CC` in all its forms, also set by the script itself, and a script that starts another Cargo.
* `random_c.py BRR_CC [HISTORIES [FIRST]]`: C files that ask for headers in many ways, and random changes between compilations. Each object has to be the one that the compiler writes now, whether it was reused or not. With the front end before
  its last corrections, 35 of the first 60 histories were wrong.
* `scripts.py CARGO RUSTC`: the job slots of build scripts. A script that only looks for free slots gets some although others wait in line for each one, never more than 8 and its own.
  Those that it does not use go back while it runs, and all of them are back in the end, also after a script that fails or keeps them. Only a long script on the longest path gets them at once,
  and none below `make`.
* `clibs.py CARGO RUSTC`: outside crates that are C libraries, too. Only the Rust library is built, unless somebody asks for the other one, and nothing is built twice.
* `failing.py CARGO RUSTC` or `failing.py BRR`: builds with errors. Crates fail while a dependency is still compiled, and others need both. Each error is said once, nothing about crates that only follow from it, and after the correction the build succeeds. Headstart's Cargo stopped with a panic there.
* `make.py OUT`: two builds with `brr` below one `make`, which tells them about its job slots through a pipe or a file with a name (since make 4.4). No more jobs may run than `make` allows, besides one for each
  build script, also if the scripts are known to take long, and all slots have to be back afterwards.
* `random_errors.py CARGO RUSTC SEEDS`: random workspaces with errors and warnings, built with and without `-Zheadstart`. Both have to say the same, also after some of the errors are corrected. The seeds
  in `tests.sh` are some that failed with the Cargo before its panic was fixed.
* `random_use.py OUT SEEDS`: somebody works with `brr`: edits of all kinds, errors, corrections, interruptions, tests and release builds, in random order. Each build has to end as the sources say, and
  the program has to print what they say.
* `slots.py RUSTC`: many short compilations with only a few job slots. Each has to end, and to return all slots.
* `links.py OLD NEW`: two compilers have to give the linker the same command and the same lists of symbols.
* `commits.py BRR REPOSITORY PACKAGE PROGRAM -- ARGUMENTS`: builds a program after each commit of a clone, always on top of the last build. Every ten commits, it has to print
  the same, with the same warnings, as one from nothing.
* `commands.py OUT`: runs `brr` with `run`, `test` with doc tests, `doc`, `check`, `--release` and `--target`, with both backends. It also checks that a new version of
  rustc-brr uses nothing that the old one has compiled.
* `times.py RUSTC CARGO WRAPPER`: files that get a new time but keep their content, edits that are undone, and two branches in turns, with `build`, `check` and
  `test`. It says for each step which crates have to be compiled and which must not. No library may be newer than the file system says.
* `huge.py RUSTC`: rustc stops using huge pages when the kernel has fewer than 64 free ones, and only then. With `bwrap`, also for numbers that this machine does not have.
* `memory.py RUSTC`: compilers that hand their memory on to one another write the same files and messages as others. Many run at once, in pools that are large, full of rubbish or much too small, and some
  are killed. Also with 14 wrong or damaged pools.
* `fork.py RUSTC`: macros that fork while rustc uses such a pool, and work on in both processes, start programs, or leave a process behind.
* `programs.py RUSTC [OTHER]`: small programs about trait bounds, conversions, `Copy`, the choice of impls, lints and calling conventions, each with several settings. They have to give the known error, or the known output.
* `pool.py CARGO RUSTC`: which builds have a pool, also with limits for files and addresses, that all compilers of a build have the same one and use it, that it is gone afterwards, and that build scripts and programs do not get it.
* `others.py RUSTC CARGO WRAPPER`: an object file of yours with a name that the compiler uses too, builds that are stopped while a linker runs, a rustc that goes on after its Cargo was killed, and a finished
  program that something else has changed. Also whether a linker sees the same command each time. The programs have to be right after that, and your file as it was.
* `numbers.py RUSTC [OTHER]`: a program that casts all types of numbers to integers, also at the ends of their ranges, and calculates and compares with all but `f16` and `f128`. With Cranelift, linked in two ways and at each optimization level, it has to print the same as with LLVM.
* `killed.py WRAPPER`: Cargo is killed while rustc works, and the next one compiles what rustc had read. The old result must not be kept.
  The same for a program that is linked again later, also with another linker in `PATH`.
* `threads.py RUSTC...`: how many threads the compiler detaches, in six kinds of compilations. Only those that stay until the end may be.
* `personality.py RUSTC`: programs and libraries without `std` that bring their own `eh_personality`, and crates for eight targets, four of which cannot unwind with Cranelift.
* `fuzz.py RUSTC [OTHER] [PROGRAMS [FIRST]]`: random integer arithmetic, most of it with 128 bits and constants. Cranelift must not panic at any optimization level, and each program has to print the same as with LLVM. Programs 7 and 14 made it panic on x86-64 before our fix.
* `same.py RUSTC`: functions that differ in one thing each give the same object files as when each function is compiled, and print the same as with LLVM. Some have to share their code, and some must not.
* `everyday.py OUT CARGO`: commands that the other tests leave out, such as `install`, `bench`, `fix`, `package`, `rustc` and `--message-format=json`, next to the same ones with an official Cargo. They have to do and say the same.
* `profiles.py OUT`: settings that projects have in `[profile.dev]` and `[profile.release]`, such as `lto`, `panic = "abort"`, `strip` and `split-debuginfo`, with both backends, and with edits in between.
* `dylib.py OUT`: Rust libraries that are linked dynamically, as in development with bevy. After each edit, the program and the tests have to say what the sources say.
* `sections.py RUSTC CARGO WRAPPER`: programs with all sections, those that can only be linked without some, and the message for a symbol that
  is really missing.
* `order.py CARGO RUSTC`: a project whose slow build script nobody but the program needs. With times, that script has to start among the first two. The
  result has to stay the same without times, with a damaged file, with one that cannot be written, and with two builds at once.
* [equal.py](../suite/equal.py) `PROJECT rustc-brr N`: after each of N real commits, all machine code has to be that of a build from nothing.
  [equal_test.py](../suite/equal_test.py) checks that it notices a single changed byte.
* [works.py](../suite/works.py): the programs that it builds do the same work as those of the official compiler.
* [suites.py](../suite/suites.py): the projects' own tests say the same as with the official compiler, after a full build and after an edit.

`tests.sh` runs all but `links.py`, `commits.py`, `library.py` and the last three, with the flags of `brr`, with Headstart's Cargo and with an ordinary one, and for linking also with LLVM.

## Tried and dropped

Linking while the incremental state is saved, and more codegen units in incremental builds were not
faster (H-de9378ef and H-e3f2928f, H-b4c8667d). Computing the live symbols before the dead-code check of the modules frees threads that
wait for them, but a check did not get faster (H-f5e39b54). The code of these is not in the patch.

BOLT, which orders the code of the finished compiler anew, made a check only 1% faster (H-284bbe36), and optimized procedural macros
(`profile.dev.build-override`) made a clean build take 17% longer (H-70c1b941).

When rustc ends, the kernel needs up to 24 ms to take back the memory of a large crate. A rustc that said that it was done before that, and a
wrapper that did not wait for the rest, saved nothing in 20 rounds of four projects (H-3155badb).

Metadata that several threads encode in chunks made `cargo check` after an edit 4% faster in ruff and 3% in rust-analyzer, but 4% slower in uv, and
full builds in no project faster, in 24 and 12 rounds ([data](../suite/results/chunks.jsonl), [full builds](../suite/results/chunks-clean.jsonl), H-02a2ca6b).

After a restart, the compiler comes into memory page by page, as it is used, and rustc then takes 10% longer to start. A Cargo that read `librustc_driver`
in one go before the first build made this first `cargo check` of ripgrep twice as slow (0.43 and 0.22 s), since rustc only needs 10% of the file, and later
ones not faster ([data](../suite/results/evictreal.jsonl), 12 rounds, H-38b1276f).

## Limits

### Programs, memory and builds that end

* **The programs run slower.** Those of development builds took 0.9 to 1.5 times as long as with the official compiler in ripgrep, rust-analyzer and uv, and 3.0 to 3.9 times in ruff
  ([all tasks](../../docs/results.md#speed-of-the-programs)). `BRR_BACKEND=llvm` avoids that.
* **Cranelift does not know all processor instructions of `std::arch`.** It puts a trap in their place, so the program ends when it gets there, and only warns during the
  build. Cargo hides warnings from dependencies. It also cannot do link-time optimization: with `lto` in `[profile.dev]`, the build ends with an error. Nor can it write assembler or LLVM's intermediate code (`--emit=asm`, `--emit=llvm-ir`). `BRR_BACKEND=llvm` has none of these problems.
* A full build needs more memory at its peak, because the pool only gives it back at the end. In one build each, the peak rose from 3.6 to 6.1 GB in uv, from 4.1 to 6.2 in ruff, from 4.7 to 6.0 in rust-analyzer, and from 1.5 to 2.2 in ripgrep. `BRR_POOL=` switches the pool off.

### What a rebuild can miss, and what it does too often

* **A macro that reads a file and tells nobody:** Cargo compiles a crate again after a change in any dependency, and that happens to
  pick up the file. The wrapper leaves this compilation out, so the old content can stay longer. The same goes for a C library
  that no build script of Cargo made. Macros that name the file (`include_str!`, `tracked::path`) are fine, and so are build scripts.
* rustc no longer notices by itself when crates do not fit together, because the crate hash covers less. The wrapper has to be
  used whenever the flag is.
* **Edits in the program itself take a little longer than they could**, 8% to 9% in ripgrep and uv (3 rounds): what the program has used
  is written down for the next build.
* If lines move in a file, dependents that use generic or inline functions from there are compiled again, because their debug
  information contains these lines.
* A library with a warning that quotes the source of another crate is compiled again whenever that file changes.
* The wrapper keeps nothing if `librustc_driver` is not in `../lib` of the compiler, as with a script or the proxy of rustup in its place.
* The wrapper recognizes the compiler by the time and size of its files.
* If a macro starts a program that stays in the background and keeps its input open, the next compilation of that crate waits for it, too, with the message about an older compiler. Programs that a macro
  starts without an input of their own get an empty file, not `/dev/null` as from Cargo. The locks are not tested on network file systems, and do not help if the target folder is deleted while an older compiler still runs.

### Your settings and tools

* `brr` puts its own flags before yours, from `RUSTFLAGS` or `.cargo/config.toml`. Only a `--jobs-frontend=N` or `-Zthreads=N` of yours replaces that of `brr`.
* `brr` also takes the place of `rust-toolchain.toml`, of your own `RUSTC_WRAPPER` (such as sccache), and of `debug` in `[profile.dev]`. For full debug information, set
  `CARGO_PROFILE_DEV_DEBUG=full` and `BRR_BACKEND=llvm`. Cranelift does not describe local variables, so a debugger does not show them.
* `brr nextest run` works, but cargo-nextest starts Cargo a second time without the options that `brr` gives it, such as `-Zheadstart` and `-Zmemory-pool`. So its builds lack what these give. The same goes for other
  commands that start Cargo themselves.
* There is only the standard library for the machine that `build.sh` ran on. For another target, such as wasm32, the build ends with `can't find crate for std`. Use your ordinary Cargo there.
* `brr clippy` does not work, because Clippy has a compiler of its own. Use `cargo clippy`, best with another target directory.
* In dev builds, C code of dependencies has only line numbers as debug information, like Rust code, and some of it is slightly optimized, which it can see (`__OPTIMIZE__`). `BRR_CC_DIR=` switches that off. Mostly tested with gcc
  and C; with clang and C++ only in three crates (zstd, blake3 and ring).
* A build script can hand `brr-cc` on to `make` or `configure` in any variable. If it does so in a file, in an argument, or for a single command in `sh -c`, and sets `CC` to another compiler as well, `brr-cc` runs that other one.
* CMake calls the compiler with `-MT`, which `brr-cc` does not understand. So C code that is built with CMake keeps its debug information, and is only compiled as the script says.

### Differences from the official compiler

* If a crate fails, some errors differ from those of rustc without the flags: `-Zearly-collection` and `-Zmetadata-beside-lints` can add
  errors that rustc only finds when it generates code. `#[expect(...)]` for a lint that comes from there depends on which thread is first.
* Messages name files of the standard library as `/rustc/VERSION/library/...`. The official compiler has a hash there. Tests that compare messages word for word can fail.
* **Two builds of the same source do not always give the same bytes.** With several threads, the metadata of crates with `async fn`, async methods in traits, or `impl Trait` with
  lifetimes differs a little from build to build, and messages of the type checker come in any order. Of several
  endless recursions, any one may be reported. rustc does this with `--jobs-frontend` alone, too.
* A library that was left out can have its own copy of a generic function that a build from nothing would take from another
  crate. The code is the same. `equal.py` counts these cases: up to 3 among half a million functions and constants after 4 commits of uv, and none in rust-analyzer and ruff
  ([log](../suite/results/equal-ready.txt)). With the version of 2026-12-29, it was up to 20 after the same commits of uv ([log](../suite/results/equal-release.txt)). With the version of 2026-12-26, it was up to 6 after 8 commits of uv, and none in the other three projects ([log](../suite/results/equal-final.txt)).
* Debug information of a dependent can contain an old checksum of a source file of another crate. Only DWARF 5 has these.

### Not tested

* Windows, macOS, and unstable language features.
