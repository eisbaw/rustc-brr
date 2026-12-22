# Inference from resolved declarations

Use `nix-shell --run 'just lexer-infer'` on GX10 after preparing
the [pinned release pair](../typed-declarations/README.md). The [driver](run.py)
requires the pristine bootstrap artifacts, including stage0-sysroot.
Keep the stage1 builds in the ordinary incremental and release directories.

## Ownership and scheduling

A guarded fork parses, expands and resolves the full lexer. It supplies
[QIN4](../resolved-declarations/), including the external method universe,
local signatures as syntax, trait scope and resolved paths. There are no
local inference, THIR, MIR, loan or selected-method tables in the upload.
The [worker](worker.cu) checks the frame of a trusted compiler product.
It rejects QIN5. Only use these workers on trusted, pinned inputs.

The [pipeline](pipeline.cuh) allocates numeric arenas after the immutable
declarations. On the GPU it mirrors syntax, constructs the pinned
[type schemas](declarations.cuh), reads signatures and resolves
[method candidates](methods.cuh). One lane per independent owner walks
a bounded [inference stack](solve.cuh) including its nested closures.
It propagates expected types and checks arguments, patterns, obligations,
coercions, bindings and captures. This schedule parallelizes independent
owners. It leaves branches and type dependencies inside one owner serial.
A publication pass assigns disjoint adjustment ranges. Successful roots
feed [parallel lowering and emission](../lexer-parallel/).
Ordinary requests perform one upload and one terminal readback.
The separate `--facts` diagnostic replays a completed submission and
copies additional tables for offline checking. Its time is excluded.

## Scope of the evidence

This is a finite type system for the reachable escape graph. The intrinsic
signatures and applicable trait implementations are specialized to one
core hash. The [external reader](core.rs) uses the pristine compiler
driver on an empty crate to check 17 declarations, including constructor
and trait identities, plus the relevant implementations. The
[offline comparison](infer_check.py) checks substitutions, adjusted
types, method choices, shared captures, pattern bindings and control
flow, allowing different arena indices. The typed control uses the
same backend. An independent pristine build supplies THIR and program
behavior. Conflicting loans, a wrong receiver, a mismatched scalar
and removal of an available trait method must fail without an object.

Only the nine reached definitions feed native publication. There is
no general impl search, region solver, arbitrary generic support or
library metadata. The all-body request records the first rejection.
The existing lexical loan and move checks and private abort-only
calling convention still apply. The experiment times a single
translation unit through a relocatable object. Whole-graph Cargo
speed and quality require separate evidence.

The warm typed worker control uses default QIN5. The randomized
compiler-launch measurements use fast QIN5 and canonical QIN4. Three
post-warmup groups include the complete fresh projection and cold worker.
