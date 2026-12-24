# Runtime MIR for the original lexer exports

Run `nix-shell --run 'just lexer-runtime-mir'` on GX10 after preparing the
[compiler pair](../../docs/gpu-experiments.md) and pinning the checked out sources. The
private reader also runs offline with
`python3 -B candidates/lexer-runtime-mir/parity.py runs/<directory>`.
It needs the captured THIR, MIR, import dumps and client outputs.

The worker starts from resolved HIR with pinned external declarations or
host-typed HIR. The existing native schedule emits a lexer object. The
[device builder](lower.cuh) uses the same resident body and place tables
to allocate dense locals, turn places into projections, assign block
numbers and thread non-executable edges. Pattern success reaches the
binding and failure skips it. [Block emission](blocks.cuh) writes runtime
operations, including explicit FnMut argument tuples and capture fields.
The [layout pass](layout.cuh) assigns ordered offsets for the types,
strings and bodies. The GPU uses a 256-thread prefix scan. The matched CPU
worker serializes in the same order. A failure prevents writing the file.

The single terminal transfer contains an ELF followed by LRM1. This private
format uses original definition IDs, sparse type IDs and little-endian
base-128 unsigned integers. Each body has local zero for the result, arguments
including any closure receiver, bindings and temporaries. Role 2 denotes a
mutable receiver of the given closure type. A block has a single operation
and explicit successor indices. Zero denotes an absent edge. The table keeps
one scalar outside the 35 bodies. It currently handles unescaped strings and
no relocation graph or promotions. Bounds include 512 locals per body and
12 projection steps. Use trusted compiler inputs only.

## Comparison limits

[The reader](reader.py) checks framing and resolves indices.
[The comparison](parity.py) checks definite assignment, whole-local moves,
call and aggregate argument order, types, guard and cleanup paths,
substitutions and the allocation inventory. [Decision checks](decisions.py)
compare reachable outcomes to independently dumped stock MIR after drop
elaboration, preserving calls and observable operations on each path.
The native form uses many more blocks, retains calls that stock later
inlines and routes unwind through explicit resume blocks. The generic
arguments in this example are borrowed. It exercises no owned generic
destructor. The stock metadata import separately provides original exported
identities, arities, allocation uses and surviving helper substitutions.

A pristine client checks every Unicode scalar on the original and modified
source. The private reader executes the exported whitespace decision tree
at its literals, stock positives and other representatives. Other bodies
undergo structural and path checks. This is a bounded comparison. It cannot
establish full semantic equivalence, partial moves or lifetime correctness
for arbitrary Rust. The ELF and LRM1 are parallel outputs of native lowering.
The existing rustc metadata encoder does not consume LRM1. Full metadata
publication and original downstream generic execution remain open.

Worker times include one upload through terminal transfer, excluding process
startup and host projection. Report the first sample separately and take
the median of the remaining eleven. Traces come from separate invocations.
Arena sizes cover the explicit indexed allocations. They exclude CUDA
context, thread stack and host memory. The Python reader and pristine oracles
are offline diagnostics and supply no compiler input.
