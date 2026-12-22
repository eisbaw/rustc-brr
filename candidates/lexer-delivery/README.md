# Stock Cargo client for a typed CUDA lexer graph

After preparing the [paired toolchains](../typed-declarations/README.md),
run `nix-shell --run 'just lexer-delivery'` on GX10. The [driver](run.py)
materializes a separate locked path workspace under runs. It extracts
the ordinary Rust part of the [reference caller](../lexer-token/caller.rs)
and a copy of the complete registry lexer. The only upstream dependency
is unicode-xid 0.2.6. A separate stock build and resolved projection
pin its metadata bytes, crate identity and hash before the timed trials.
All Cargo builds use frozen release inputs, panic abort and one codegen
unit. The frozen benchmark suite is unchanged.

## Boundary

The [wrapper](wrapper.py) forwards Unicode and client compilations to
stock rustc. For rustc_lexer it sends the actual Cargo input through the
guarded [fast typed exporter](../lexer-packing/). This runs expansion,
resolution, type checking and capture inference on CPU. The native
[worker](../lexer-token/) lowers 74 bodies, reads the sentinel constant
and emits the 27 reached definitions into one object. CUDA gets one
typed upload and returns one result. A fresh random suffix, supplied as
a kernel parameter, names the entry in the emitted ELF.

The host extracts the exact pinned declarations of Token, TokenKind,
LiteralKind and Base, including the derives. Stock rustc compiles those,
the [seven-word ABI conversion](adapter.rs), two Unicode wrappers and
the Rust metadata. The private entry symbol connects these pieces.
The wrapper stages the object inside the rlib, compares the archived
bytes with the worker reply, checks the separate rmeta and updates the
dependency list for the three source files. Publication precedes the
client compilation. This supports only first_token on nonempty valid
UTF-8 with the pinned layout. It has no tokenize iterator, generic
unescape exports or general ownership proof. The CPU adapter does no
lexical classification.

## Measurements and checks

One warmup and three randomized groups compare clean empty targets
for pristine rustc, disabled fork, CPU and CUDA. A separate series
uses a [persistent process](resident.cu) per backend with a
[local client](client.py). This retains the CUDA context and serializes
requests. Each request allocates arenas and compiles fresh input.
The report separates startup and Cargo elapsed time including wrapper,
validation, metadata, native archiving and final linking. The worker
count covers Cargo attempts, excluding the independent profiling replay.
The locked graph is a dependency chain with no cross-crate overlap.

Compare every output slot and native bytes after normalizing only the
entry suffix. Inspect the archive and trap the exact per-build entry
and five other linked symbols. Exercise the slash sentinel edit, a
visibility break, repair, fresh references and zero-request no-op.
Challenge the staging checks with a previous native reply and a previous
standalone rmeta or embedded lib.rmeta, and force a forbidden host MIR query. Separate profiles
check the original projection and object bytes. Runtime checks repeat
71 cases 1,024 times on CPU 6. These are exploratory measurements.

Run `nix-shell --run 'just lexer-audit'` to exercise the declaration
and lifetime boundary and the dependency check. This uses the same
locked Cargo workspace and explicit negative controls. The 27 native
definitions are selected only from the typed source. Host encoding and
archive checks, including validation of the embedded ELF metadata
payload against the emitted rmeta, are charged to the Cargo build.
