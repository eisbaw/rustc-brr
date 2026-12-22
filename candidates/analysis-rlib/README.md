# Importing functions from native HIR compilation

On the prepared GX10 release checkout, run
`nix-shell --run 'just analysis-rlib'`. The [experiment](run.py)
uses fresh targets and the verified compiler pair. It rebuilds the CUDA
worker and prints the output directory. It requires the pinned lexer,
measureme tools, strace and Nsight Systems. Each request compiles the
original `is_whitespace` function from rustc_lexer 0.1.0 and one arithmetic
function. The project still cannot import the complete lexer this way.

## What runs where

1. The library driver starts another copy of the fork with the original
   arguments and the [resolved declaration policy](../resolved-declarations/README.md).
   This CPU process parses, expands and resolves the source, then writes
   QIN4 into a temporary directory. Body type checking and MIR providers
   are guarded. The parent checks that the source has not changed and
   binds the compiler settings, source and QIN bytes into a namespace.
2. The worker receives a 24-byte HIR4 header, a 32-byte namespace and
   the complete QIN4 image. The CUDA path uses a single upload. It runs
   primitive inference, checked lowering, loan checks, declaration
   construction, [parallel object layout](../parallel-object/README.md),
   AArch64 encoding and mapped publication. The final result contains the
   namespace, count, 48 bytes per function and the complete ELF. No
   intermediate declaration or instruction requests return to rustc.
   The indexed CPU control shares the analysis and encoding helpers and
   uses serial layout. The outer exchange includes request and response
   checksums for detecting mixups within a trusted process tree.
3. The [host decoder](../resident-mir/rust/compiler/rustc_driver_impl/src/gpu/whole/library/analysis.rs)
   checks visibility, crate and symbol identity, argument and result
   types, section geometry and string and code extents. A second query
   context uses the existing SRC2 declaration-only AST encoder. It
   resolves those declarations, tracks source and worker dependencies,
   encodes metadata and packages the validated code. Its local body,
   MIR and monomorphization providers are guarded. Metadata-only emission
   still validates code and discards the ELF. The same pinned stock
   sysroot is used for selected libraries and their pristine consumers.

The interface uses safe foreign functions with Rust ABI and explicit
link names. It retains foreign-item semantics. The experiment is limited
to a single input file and up to 256 safe public non-generic root
functions with supported bodies and up to eight primitive parameters.
It accepts explicit bool, char, u32 and u64 scalar paths. It has no
exported generic MIR, CTFE, allocation graph or aggregate layout
transport. It requires an aborting optimized profile. No worker input
from an untrusted source is supported. Stock and disabled compilers
use their own matching sysroots.

## Controls and interpretation

The pristine Rust client imports the combined archive by name, checks
every Unicode scalar and exercises arithmetic wrapping. A second pristine
Rust caller compiles from metadata alone. A small C main invokes the
already compiled caller object. The link must succeed with the current
archive and fail with the previous body-only revision. Separate worker
faults return old declaration bytes, a changed argument under the current
scope and old code inside fresh receipts. These and a forced local MIR
query must fail without selected outputs in both emission modes.

The two self-profiles in each diagnostic run distinguish syntax preparation
from metadata processing. A separate device replay verifies the output
bytes and kernel sequence. Wall samples use independent one-shot compiler
processes in shuffled order and exclude the diagnostic tools. Worker
wall time includes setup and the device region. Packing includes the
projection process. These nested costs must not be added again. Client
time includes program startup. This experiment measures library production
and consumption separately. The Cargo build is a separate measurement.
