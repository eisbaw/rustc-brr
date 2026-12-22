# Resolution through native object for the whole lexer

Run `nix-shell --run 'just lexer-resolved'` on GX10 with the
[paired compilers](../typed-declarations/) and profiling tools. The
[driver](run.py) records external declaration setup once. A separate
empty-crate reader checks the signatures against the pinned sysroot.
The 144-byte trailer contains a LEX1 header, the byte iterator impl,
26 method identities and the [ICD1 inventory](../iterator-infer/).
The host fork expands and resolves the original source and supplies
untyped QIN4. No local body type query is required.

[Native inference](profile.cuh) validates the declaration vocabulary,
reads signatures and assigns each root and its nested closures to a
single thread. The derive and escape checkers specialize to the
declarations, predicates and expression forms in this revision of
rustc_lexer. They share adjustment publication and the [same backend
and limitations](../lexer-module/) as the typed candidate. In particular
this experiment does not validate arbitrary extra callback predicates,
solve general Rust obligations or compute all region constraints.

The timed worker returns one native object with a private ABI. Fresh
process samples include projection, staging, worker startup, transfers
and object output. Add the separate reader setup for a first build
with no inventory. The worker samples exclude that setup and projection.
Independent typed, stock and diagnostic replays compare inferred facts,
selected control flow and drop behavior, native bytes, client events,
unwinding and a rejected borrow. A callback range edit and its revert
exercise the same source path. These comparisons, profiling, linking,
metadata and Cargo are outside the object measurements.
