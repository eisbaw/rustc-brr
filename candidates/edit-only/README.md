# Recompile only the edited functions

`edit_only.rs` is a `RUSTC_WRAPPER`. The first build of an executable is a
normal one that also keeps its objects. When a later build differs only in
plain function bodies, rustc gets the same crate with every other plain body
replaced by `loop{}`, at unchanged positions. rustc itself checks the edited
functions against the real crate and compiles them. mold links the result over
the kept objects. Anything else is a normal full build. It runs on the CPU.

```sh
sh build.sh                       # inside a Nix shell with cargo, rustc and mold
RUSTC_WRAPPER=$PWD/bin/edit-only cargo build
python3 check.py RIPGREP          # timing, error messages, required full builds
```

Set `EDIT_ONLY_LOG` to a file to see which path each build took, why, and how
long the steps lasted.

## What makes a body plain

`source.rs` decides from tokens. The function must not be generic, `const`,
`async`, in a trait or a generic `impl`, or return `impl Trait`. Its body must
contain no items. Attributes must be on a short list. Such a body cannot affect
other functions, so their earlier checks remain valid.

## Guards

* Code built from an edited function's closures is always recompiled. Its symbol
  name does not change when the captures do.
* A blanked body that turns out to be needed stops the fast path.
* An error outside the edited functions causes a full build.
* The direct mold command must reproduce the normal binary byte for byte before
  it is used.
* Kept state is tied to arguments, environment, dependencies, the compiler and
  the exact source text rustc read. A failed build does not replace it.

## Known differences from a normal build

* Functions below an edit that adds or removes lines keep their old line numbers
  in panic messages and debug information until the next full build.
* Edits that make other code unused or used give no dead-code or unused-import
  warning until then.

## Not covered

* Library crates, `cargo check`, tests, release builds and other linkers.
* Crates whose full build has warnings. They always get a full build.
* Edited functions are always compiled as one unit on one thread.

The driver uses rustc's internal interfaces and must be rebuilt for each rustc.
