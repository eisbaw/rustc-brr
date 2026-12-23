# Reuse of compiler work between builds, target directories and worktrees

A `RUSTC_WRAPPER` for dev builds. It keeps what rustc made, in a store that all
builds of a user share, and gives it back when it still holds. CPU only. It tries
three things, from cheap to expensive:

1. The same crate was compiled before from the same input: copy the result.
2. The crate changed: let rustc compile it with the incremental cache of the
   earlier build that had the most source files in common. rustc then repeats its
   checks only for what changed, and generates code only for the parts of the crate
   (codegen units) that changed. A cache works in any directory.
3. Nothing is known: compile, and keep the result and the cache.

```sh
sh build.sh                       # inside a Nix shell with cargo, rustc and mold
REUSE_STORE=$HOME/.cache/reuse RUSTC_WRAPPER=$PWD/bin/reuse cargo build
python3 cases.py                  # small workspaces, compared with stock
python3 cases.py random 1 60      # random edits, worktrees, clean builds, interruptions
python3 clean.py RIPGREP 3        # clean builds of unchanged code
python3 changed.py RIPGREP 3      # clean builds after an edit
python3 commits.py RIPGREP 13 0   # real commits, each in a new worktree
```

`REUSE_LOG=FILE` records hits, misses and times. `REUSE_LIMIT=GB` sets the size of the store, 20 by default. Once an hour,
what was not used for the longest time goes first until the rest fits.

## Files

* `store.rs`: the wrapper.
* `options.rs`: what a command line refers to outside of rustc, such as libraries and the linker.
* `places.rs`: directories in results, and how a result moves to another one.
* `files.rs`: files of the store, stamps, and the size limit.
* `driver.rs`: rustc, except that its cache does not depend on two directories.
* `hash.rs`: BLAKE2b.

## What has to be the same

* The compiler, all options, the current directory relative to the workspace, and the variables Cargo sets.
* The contents of all files that rustc reported as read, and the values of all variables that it reported. A module's
  other possible file must still be absent.
* Files that options name, and the files in all directories given with `-L`.
* For a library, the metadata of the crates it names. That file says everything rustc learns about another crate, and
  contains the hashes of those behind it.
* For a program, a test or a procedural macro, also the results of all libraries in it, directly used or not, the linker,
  and the variables that the linker and the Nix scripts around it read.
* `Cargo.toml` of the crate and the workspace, for a crate that uses procedural macros. Some macros read it.

A result is not kept if one of these files was written after rustc started, because nobody knows which version it read.

A library is recognized by a note next to the target directory. The note counts only while the size, time and inode of
all its files are those that were noted, and while the directory has the name it had then.

## Directories

Results contain the workspace (debug information, metadata) and the build directory (code from build scripts). rustc
writes these with a tail of `/.` that makes them all 200 bytes long. The store has a mark in their place, and each user of
a result gets its own directory at the same offsets.

A result is used only in its own directory if it contains the directory in another way, or if the crate reads a variable
that holds it. `env!("CARGO_MANIFEST_DIR").len()` depends on the directory without containing it. The exception is
`include!(concat!(env!("OUT_DIR"), "..."))`, which depends only on the file.

rustc's incremental cache depends on the current directory, the output directory and the paths of libraries. `driver.rs`
gives rustc constant names for these. Code that comes from a library still has the library's directory in it, and rustc
does not know that. So caches are marked and filled like results, and each crate has its cache in a directory of its own
for each worktree, `reuse/caches` in the build directory, instead of `incremental`.

Nothing is stored that still has a directory of somebody else in it, for example from a library that was built before its
worktree got another name.

## Calls that always go to plain rustc

Split or compressed debug information, `dylib` crates, `--remap-path-prefix`, `--sysroot`, `--print`, options from a file,
Clippy, and more than one `--emit`. Programs with a linker script, a thin archive, a linker map, or any linker option that
`options.rs` does not know are compiled each time.

## Known differences from a normal build

* Full paths of sources in the workspace have `/./.` in them: in debug information, in panics of generated code, and in
  `file!()` where the source was included by its full path.
* What a procedural macro prints with `println!` is only shown when it runs. `eprintln!` is shown every time.
* Procedural macros must give the same answer for the same input. One that reads a file or a variable without telling
  rustc gives its old answer.
* A library that the linker finds in its own standard directories is not noticed when it changes.
* A crate that uses `OUT_DIR` only to include files, and also calls a macro of another crate that computes something from
  the name of that directory, can get the value of another worktree.
* After a build without the wrapper in the same target directory, programs are linked again and are not kept until their
  libraries are built with the wrapper. After a target directory got another name, this goes for all crates that use one
  of the libraries in it.

## Not covered

* Only 64-bit Linux. Only rustc 1.99.1 has been tried, on one machine, with ripgrep and small workspaces. `driver.rs` uses
  rustc's internal interfaces. Without it, or with another rustc, a changed crate starts from nothing in a new worktree.
* The store notices files that are missing or cut short, and writes results to the disk before they count. It does not
  notice other damage.
* It relies on the clock of the file system, so not on a network file system.
