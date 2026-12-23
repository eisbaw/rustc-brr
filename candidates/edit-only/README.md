# Recompile only the edited functions

A `RUSTC_WRAPPER` for the edit, build, run loop. The first build of a crate is a
normal one that also keeps its objects. After it, a background process reads and
expands the crate with every plain function body left open, and waits. When a
later build differs only in plain bodies, that process forks. The copy fills in
the new bodies, lets rustc check and compile just those functions, and writes
them into free space in a copy of the program. Anything else is a normal full
build. It runs on the CPU.

## Library crates

An edited library gets a new `.rlib`: a copy of the kept one in which the old
functions are undefined, with the new object as one more member. Any linker can
use it. Its metadata stays that of the full build, because a plain body does not
appear in it.

Cargo then runs the wrapper for every crate that depends on the library. Libraries
whose own source is unchanged finish at once. The executable is patched with the
new objects of all libraries. A library gets a background process with its first
edit, so that edit takes longer.

```sh
sh build.sh                       # inside a Nix shell with cargo, rustc and mold
RUSTC_WRAPPER=$PWD/bin/edit-only cargo build
python3 cases.py                  # small crates, compared with stock
python3 check.py RIPGREP          # ripgrep; name a suite to run it alone
```

`EDIT_ONLY_LOG=FILE` records which path each build took, why, and how long the
steps lasted. `EDIT_ONLY_NO_SERVER=1` does without the background process.

## Files

* `client.rs`: the wrapper. Asks the background process, or starts the compiler side.
* `plan.rs`: which commands qualify, and where their kept build lives.
* `edit_only.rs`: full builds, edits without a background process, and what rustc compiles.
* `plain.rs`: what rustc knows about bodies, and what a build read.
* `source.rs`: finds function bodies from tokens, and compares two texts.
* `warnings.rs`: repeats the warnings of the full build.
* `snapshot.rs`: the background process.
* `patch.rs`: puts objects into the free space of a linked program.
* `library.rs`: puts an object into a library archive.
* `elf.rs`: reads object files and programs.
* `memory.rs`: memory for a process that lives for one edit.
* `clean.py`, `width.py`: time clean builds, by compiler setup and by number of cores.

## What makes a body plain

The full build decides, with what rustc knows after its checks. The function must
not be generic, `const`, `async`, inlined into other crates, `extern`, or made by
a macro, and nothing in it may define an item, also not through a macro. A file
that is loaded as two modules has no plain bodies. Attributes that could see the
body, such as attribute macros on the function or around it, rule it out. Such a
body cannot affect other functions, so their earlier checks remain valid.

An edit may still bring an item into a body. Then there is a full build.

## From fastest to slowest

1. The background process compiles the edit and patches the program.
2. It compiles the edit and mold links it. This happens when the new code needs
   a library function that is not in the program yet, or something the patcher
   does not know. A process with those functions then takes over.
3. Without a background process that is ready, rustc reads the crate again with
   all other plain bodies replaced by `loop{}`.
4. A full build.

## Guards

* Code built from an edited function's closures is kept only if the closure's
  captures, kind and signature are unchanged. Symbol names do not show that.
* A body that was left out but turns out to be needed stops the fast path.
* An error outside the edited functions causes a full build.
* The direct mold command must reproduce the normal binary byte for byte before
  it is used.
* A library whose files were written by another build gets a full build.
* Kept state is tied to arguments, dependencies, native libraries, the compiler,
  the variables and files the crate reads, and the exact source text rustc read.
  A failed build does not replace it.
* An edit that reads another variable or file than the full build did, for example
  with a new `include_str!`, causes a full build. Cargo has to learn about it.
* Only plain debug builds take part. rustc's own reading of the options decides.
* An edit that is the first use of another crate causes a full build, because rustc
  loads crates on first use.
* Builds of one crate that overlap take turns. A compile whose client is gone, for
  example after Ctrl-C, ends at once.
* Should the compiler panic or expect an error that never came, a full build
  follows.
* Warnings are repeated on their new lines. If an edit may have made one untrue,
  because it uses something that was unused, a full build follows.
* A function under `#[expect]`, its own or that of something around it, always takes a
  full build, because rustc reports an expectation that is no longer met.
* The patcher gives up on any relocation or section it does not know.

## Known differences from a normal build

* Functions below an edit that adds or removes lines keep their old line numbers
  in panic messages and debug information until the next full build.
* `line!()` in a constant or static below such an edit keeps its old value too.
* Lints that look at the whole crate do not notice that an edit made other code
  unused. With `#![deny(warnings)]` such an edit builds, and stock would refuse it.
* Procedural macros must give the same answer for the same input, as rust-analyzer
  also assumes. One that counts, or reads the clock, a file or a variable without
  telling rustc, can give old and new code different answers.
* Messages about a call into an edited library show the library's old line, and no
  source text.
* In gdb, `step` into an edited function runs past it. `break` on the function or on
  a line in it works.
* The note that a lint is "on by default" can be missing, or appear twice.
* When an edit has an error, warnings about other functions are not shown, and a hint
  about a similar name can appear that stock would not give.
* Link errors name this tool instead of `cc`.
* A patched program is a few megabytes larger and still contains the old code of
  edited functions.

## Not covered

* `cargo check`, tests, optimized builds, other linkers for executables, and
  libraries of any other kind than `lib`.
* Libraries from a registry. Cargo does not rebuild those.
* Patching on anything but AArch64. Edits are linked there.
* Edited functions are always compiled as one unit on one thread.
* Each background process holds an expanded crate in memory. It leaves after an
  hour without edits, or when its kept build is replaced or deleted.

The driver uses rustc's internal interfaces and must be rebuilt for each rustc.
Only ripgrep and the small crates in `cases.py` have been tried, on one machine.
