# Compile a library again only if something it used has changed

After an edit in a library, Cargo compiles every crate above it again. Most of these compilations give the same result,
because the edit changed nothing that they had looked at. This candidate finds that out and leaves them out. CPU only.

* **rustc** (`rustc.patch`, flag `-Zinterface-hash`) writes a hash of each item next to the metadata of a crate, and records
  which items of other crates a compilation has read.
* **A wrapper** (`cutoff.rs`, a `RUSTC_WRAPPER`) compares the two before it calls rustc. If all that a library has read is
  as before, its last result stays, and its messages are repeated.

## Build and use

1. Check out [Headstart](https://github.com/PowderworksCode/headstart) at the commit that `build.sh` names, and run its `scripts/setup.sh`.
2. `build.sh HEADSTART` adds `rustc.patch`, and makes a test build of the compiler, and the wrapper `cutoff` (needs Rust 1.91 or newer).
3. `optimized.sh HEADSTART WORK CARGO_BIN` makes a compiler that can be compared with an official one: thin LTO, jemalloc, and a
   profile from crates that the benchmark suite does not use. This takes about an hour on 20 cores.

```sh
export RUSTC=$WORK/source/rustc/build-pgo/host/stage2/bin/rustc RUSTC_BOOTSTRAP=1 RUSTC_WRAPPER=$PWD/cutoff
# only the part that leaves compilations out; any Cargo
RUSTFLAGS="-Zinterface-hash -Zstable-impl-numbers" cargo build
# everything that is measured below as "all"; Headstart's Cargo
RUSTFLAGS="-Zinterface-hash -Zstable-impl-numbers -Zparallel-metadata -Zearly-collection -Zmetadata-beside-lints -Zfast-exit \
  -Zunstable-options --jobs-frontend=8" $HEADSTART/cargo/target/release/cargo build -Zheadstart
```

`-Zcache-macros-of` is not in there because you have to decide on it (see below). `CUTOFF_LOG=FILE` says which libraries were left out,
and what the others were compiled for. If something seems wrong, delete the target directory: nothing is kept anywhere else.

## How it works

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

### Together with Headstart

With `cargo -Zheadstart`, crates start on early metadata of their dependencies, before function bodies are checked there. Whether
a library can be left out is only known when all items of its dependencies are. So early metadata is only written in a first
build. After an edit the wrapper turns it off (`-Zearly-metadata-skip`), and dependents wait for the full list. What was read from
early and full metadata is joined.

### Huge pages after an edit

The wrapper asks for huge memory pages for each crate that was compiled in the same build folder before. That saves 5% to 15% of the time
after an edit in one library (`../suite/results/again.jsonl`), and needs about a tenth more memory. In a full build, many compilers at once would
look for free blocks of 2 MB, so there it does not ask. We found no slowdown of full builds, but a few percent are not excluded
(`../suite/results/full.jsonl`).

This needs a rustc with jemalloc, which `optimized.sh` builds and `build.sh` does not, and a kernel that gives huge pages to programs that ask
(`madvise` or `always` in `/sys/kernel/mm/transparent_hugepage/enabled`; it was `madvise` here). The wrapper sets `MALLOC_CONF` for that, and
leaves it alone if it is set already. So `MALLOC_CONF= cargo build` switches it off. The linker inherits the variable, and so do programs that
macros start.

### More work at the same time

All of these need several frontend threads (`-Zunstable-options --jobs-frontend=8`).

* `-Zparallel-metadata` writes the metadata while code is generated.
* `-Zearly-collection` collects the functions to generate, and places them into units, while lints run. It starts only when types
  and borrows are checked without an error.
* `-Zmetadata-beside-lints` encodes the metadata while lints run. Nobody sees it before they are done, and not at all if one of
  them is an error.

### Less work

* `-Zcache-macros-of=NAME,...` keeps the output of procedural macros in the incremental directory. **The list is a promise by you**:
  each macro in these crates reads nothing but its input and the environment variables of Cargo. The output is made again if
  the input, the file of the macro or one of these variables changes. It is always made again if the macro asked the compiler for
  more than its input (columns, source text, other files), gave a message, or names a file or variable in its output
  (`include_str!`, `option_env!`). rustc cannot see a macro that reads a file, the clock or a global state on its own.
  **If the promise does not hold, the program silently keeps the old output** until the input of the macro changes or the incremental
  directory is deleted. A name stands for every crate with that name, your own too: `macros` in the list below is a crate of
  rust-analyzer. What a macro prints itself (`eprintln!`) is missing when its output is reused.
  `candidates/suite/setups.py` has the list for the projects of the benchmark, whose sources were searched for all that.
  Upstream's `-Zcache-proc-macros` trusts all macros and gives wrong results after some edits (H-04396444).
* `-Zfast-exit` leaves freeing the syntax tree and the global context to the end of the process.

Some changes have no flag:

* The hash of a position has the whole column. Upstream takes only 8 bits of it. In Rust 1.100.0, a function that moves by 256 bytes
  in its line looks unchanged to an incremental build, and a panic in it reports the old column.
* The tables for types and other interned values are read without a lock (`InternTable`).
* References to items and files of other crates are written by a stable hash, as described above.
* What a path stands for is in an array in the order of the syntax tree, not in a hash table.

`-Zshare-async-methods` (off by default, not measured yet): generates public async methods, and the code that drops futures, only
in the crate that defines them.

### Tried and dropped

Lowering all items in parallel, linking while the incremental state is saved, and more codegen units in incremental builds were not
faster (H-dbb78ff2, H-de9378ef, H-b4c8667d). Computing the live symbols before the dead-code check of the modules frees threads that
wait for them, but a check did not get faster (H-f5e39b54). The code of these is not in the patch.

BOLT, which orders the code of the finished compiler anew, made a check only 1% faster (H-284bbe36), and optimized procedural macros
(`profile.dev.build-override`) made a clean build 14% slower (H-70c1b941). `optimized.sh` does neither.

## What always goes to rustc

Binaries, tests, procedural macros, and crates with other crate types than `lib` and `rlib`. Also every crate after its build
script ran, or when the wrapper lacks one of the files. A crate that depends on a procedural macro is compiled again if the
file of the macro has changed.

## Tests

* `hashes.py RUSTC`: changes a small library in many ways, compiles dependents against it, and checks which of them would have to
  be compiled again. `-k` names the items that changed, `-u` lists what each dependent has read.
* `edits.py RUSTC CARGO CUTOFF`: a chain of crates that take over code from each other. After each edit, the output of the program
  (values, positions of panics, backtraces with lines) and the warnings have to be those of a build from nothing.
* `holes.py RUSTC CARGO CUTOFF`: histories that `edits.py` does not have, and that failed once: a build that fails between two
  edits, files or expansions that change their order, and builds where dependents start from early metadata.
* `ends.py RUSTC FLAGS`: crates with errors, warnings or a crash, and a link that fails. Messages, exit code and files have to be those
  of a build without the flags, also with all threads on one core. The same source has to give the same metadata each time.
* `reuse.py RUSTC CARGO`: counts how often a procedural macro runs after each of a number of edits.
* `killed.py CUTOFF`: Cargo is killed while rustc works, and the next one compiles what rustc had read. The old result must not be kept.
* `candidates/suite/equal.py PROJECT SETUP N`: after each of N real commits, all machine code has to be that of a build from nothing.
* Set `FLAGS=-Zstable-impl-numbers` for all to test that too. `hashes.py -e` makes dependents read early metadata first, and
  `CARGO_ARGS=-Zheadstart` does it in the others with Headstart's Cargo. `tests.sh` runs all of it.

## Results

The [main README](../../README.md#results-so-far) compares this with the official compiler. What it calls "Ours" has more than the
flags above: the patch and `-Zcomplete-units` from [candidates/cranelift](../cranelift/README.md), Cargo with
[candidates/critical-path](../critical-path/README.md) and `-Zcritical-path`, `-Zcache-macros-of`, the mold linker, and line
tables as the only debug information. [setups.py](../suite/setups.py) has the exact settings. Measurements of single parts are in
the Hyp records (`hyp list`, tag `incremental`).

## Limits

* If a crate fails, some errors differ from those of rustc without the flags: `-Zearly-collection` and `-Zmetadata-beside-lints` can add
  errors that rustc only finds when it generates code. `#[expect(...)]` for a lint that comes from there depends on which thread is first.
* `build.sh` makes a test build, slower than an official compiler. Compare it only with itself.
* rustc no longer notices by itself when crates do not fit together, because the crate hash covers less. The wrapper has to be
  used whenever the flag is.
* **A macro that reads a file and tells nobody:** Cargo compiles a crate again after a change in any dependency, and that happens to
  pick up the file. The wrapper leaves this compilation out, so the old content can stay longer. The same goes for a C library
  that no build script of Cargo made. Macros that name the file (`include_str!`, `tracked::path`) are fine, and so are build scripts.
* A library that was left out can have its own copy of a generic function that a build from nothing would take from another
  crate. The code is the same. `equal.py` counts these cases: 8 among half a million functions and constants after 8 commits of uv.
* The wrapper keeps nothing if `librustc_driver` is not in `../lib` of the compiler, as with a script or the proxy of rustup in its place.
* If lines move in a file, dependents that use generic or inline functions from there are compiled again, because their debug
  information contains these lines.
* A library with a warning that quotes the source of another crate is compiled again whenever that file changes.
* Debug information of a dependent can contain an old checksum of a source file of another crate. Only DWARF 5 has these.
* The wrapper recognizes the compiler by the time and size of its files.
* Not tested: dylibs, Windows, macOS, link-time optimization, Clippy as the compiler, unstable language features.
