# Real AArch64 application link control

Run on GX10 with the complete run directory from a clean
[original Cargo journey](../original-journey/). Keep its original checkout,
target directories, sysroot and toolchain available.

```bash
nix-shell --run 'just program-runtime /absolute/path/to/original-program-...'
```

This is an object replay. Each link consumes the native consumer object,
the published lexer archive and its real dependencies. The normal consumer
request and result fingerprints must match the traced CUDA response.
The separate cleanup variant panics after input acquisition. Neither
application uses the previous executable as a link input. The stock
executable provides expected output only.

GNU ld links the Rust standard library from either its static archives
or the matching toolchain shared object. Both programs use the system
loader and C runtime. The shared object exports the public Rust allocator
entry points. The pinned GPU backend emits wrappers with those same names
that reference private allocation functions. The shared control preserves
their instructions, hides their definitions and binds the four external
calls to the public allocator entries. An imported formatter address
uses a GOT load. The script charges these changes to the shared link.
This adapter is specific to the trusted pinned objects and allocator ABI.

The separate verification runs use loader traces, clean working directories,
no inherited library path and a deliberately substituted standard library.
Inspect the link maps, symbol tables, loader logs and results.json. The
first of four shuffled groups warms the system. Wall time includes object
adaptation through linker exit. Process launch and the longer scanner check
are separate. The binaries depend on the pinned runtime paths. Shared Rust
libraries change deployment and startup costs. The comparison measures GNU
link policy only and does not establish a Cargo or CUDA speedup.
