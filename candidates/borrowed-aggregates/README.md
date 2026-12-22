# Borrowed aggregates on the device

On the prepared GX10 release checkout, run
`nix-shell --run 'just borrowed-aggregates'`. [The screen](run.py)
uses fresh artifacts under `runs/`. The success case is a Rust 2021 test
crate containing the original release `cursor.rs` from rustc_lexer 0.1.0.
The Rust 2018 full package is a separate coverage probe. A refusal there
leaves the entire package without an object.

## Compiler boundary

[Inputs](inputs.py) come from the pinned fork and stock sysroot. The host
parses, expands, resolves paths and projects HIR into QIN4. The typed
control also invokes the host compiler to produce QIN3 after type checking.
QIN4 supplies structural edges and candidate declarations missing from
QIN3. Both host projections count toward the typed total. The control uses
host-selected method identities and field indices to constrain lowering.
Both policies compute the supported expression types, adjustments and
substitutions in the worker. [The comparison](compare.py) uses host typing
records and independently compiled stock THIR and MIR.

[The worker](worker.cu) accepts
`worker cpu|gpu DECLS.qin TYPED.qin|- out.o [diagnostic]`. Use `-` for
resolved-only input. These are trusted, same-build compiler products.
Framing checks include dense node identities, source ranges, file names,
source hashes and crate identities when joining the two images. Integrity
depends on the pinned inputs and the compiler generating accurate records.
A mismatched frame exits 2. A rejected body prevents publication and exits
3. E9999 marks an unsupported case in this experiment.

The CUDA path uploads one buffer. The following stages run in stream order.

1. [Signature selection](declarations.cuh) runs across bodies. A pinned
   core fingerprint and DefIndices identify library primitives. Method
   selection uses receiver type, candidate declarations, in-scope traits
   and local impl identities. Local function names have no predefined
   semantics.
2. [Lowering](lower.cuh) uses one active lane per body. It emits indexed
   values, places and branches, including the two arms and early return
   of desugared `?`. A separate pass checks overlapping loans in parallel
   across instructions. Moves through a one-armed conditional are joined
   conservatively. Scope exits and last uses release temporaries. All
   supported types have trivial destruction.
3. [Code generation](machine.cuh) computes instruction offsets per body,
   serializes the small ELF layout and symbol table, then emits instructions
   concurrently across bodies and operations. A device kernel publishes
   the complete result to mapped host memory before the terminal sync.
   The CPU control runs the same logic serially.

One-shot runs include worker startup and exit. The diagnostic mode issues
a warmup, five more compilations and a separate instrumented compilation.
Diagnostic copies of facts and body intervals follow terminal publication.
Overlapping intervals count active bodies, including rapidly refused bodies.
They do not measure warp utilization. Use the independent one-shot CUDA
trace for launch, transfer and synchronization order.

## Native interface and limits

[The caller](caller.rs) explicitly adapts to a private AArch64 C ABI.
Symbols use the prefix `agg_` plus the original item name. The constant
is exported as a zero-argument function. Inputs use x0 through x2.
A string slice occupies pointer and byte count. The record contains a
64-bit count followed by two pointers for the remaining UTF-8 range.
AAPCS64 returns the record indirectly through x8 and an iterator directly
in x0 and x1. The caller must maintain valid UTF-8 and lifetimes. Booleans
use a byte, characters use u32 and the option sentinel is 0x110000. Native
UTF-8 iteration, cloning, slicing and option operations expand inline.
The object has no undefined library symbols. The branch to a local method
uses the relative text offset. The host links the stock caller to this
object. This path supplies no Rust library metadata or general Rust ABI.

The experiment supports a two-field record in declaration order, a small
set of primitive and borrowed types, local calls on a shared receiver,
a bounded acyclic expression subset and the option form of Try. Limits
include 256 bodies, 95 operations and 32 bindings per body and expression
depth 24. General trait solving, lifetime inference, arbitrary alias graphs,
layout selection, destructors and arbitrary pattern matching are outside
this scope. Region names are erased in the type comparison. Successful
execution on the module cannot establish Rust soundness or Cargo speedup.
