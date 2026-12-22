# Typed lexer control flow

Run `nix-shell --run 'just lexer-mir'` on GX10 after preparing the
[paired compilers and registry](../typed-declarations/README.md).
The [experiment](run.py) builds the same compiler for one CPU thread
and CUDA. It passes each worker a fresh QIN5 image, an output path and
a repeat count. Each repeat begins with the entire input available on
the host. The first is excluded from warm timings. Compiler startup,
projection and the full worker process are recorded separately.

## Ownership and schedule

Host rustc expands, resolves and type checks the module, including
method selection, capture analysis and adjustments. It stops before
building local THIR. The standalone worker accepts trusted local
products of exactly that fork and format. The host checks framing
and allocates the arenas. It does not validate arbitrary cross-record
references. Do not feed the worker untrusted input.

[Three passes](compile.cuh) share indexed arenas. The first classifies
syntax, assigns the nearest closure or enclosing function and links
ordered siblings. The second indexes adjustment chains, field projections,
binding modes and pattern dereferences. The last schedules a block of
64 lanes for each body. Lanes lower distinct sites within the owner
range. Closure bodies and their creators share a HIR owner but write
disjoint code. Destinations have fixed indices so a lane can target a
sibling's code without waiting for it. No lane reads a partially emitted
instruction. The two preparation passes and body pass execute in one
stream. The device reads one upload and writes one terminal graph.
The CPU schedule calls the same functions in lane order.

The body interval includes block setup, lowering and reduction. The
lane count measures lanes processing at least one site. It does not
measure hardware occupancy or simultaneous instruction issue. The
terminal copy includes the complete sparse arena and timing records.
A later resident backend can consume the arena without copying it out.

## Representation

[LIR1](lir.hpp) uses little endian 32-bit words. Its four-word header
gives magic, body count, node count and instruction capacity. Next come
one Function per body, the indexed Instruction array, then two 64-bit
global timer readings per body. CPU times in the output are zero. Code
and function records must match across schedules. A nonzero function
error is a refusal at the indicated dense HIR site. Such a graph can
only be used for diagnostics.

The [builder](lower.cuh) assigns three instruction positions to each
dense HIR site, followed by three terminals per body and a slot per
adjustment. PC 0 and unused rows are invalid. Follow each function's
entry PC and its successors. Numeric order of PCs does not imply
evaluation order. A register index equals a dense HIR site. It can name
a value or a place. This form is mutable and requires the original QIN5
image for operand ranges and identity tables.

* `Input.a` is the zero-based formal parameter. `PatternPlace.a` names
  the parent register, `b` selects a field or all bits set for the whole
  place, and `extra` counts implicit dereferences. `Bind` targets the
  canonical local and records inferred binding mode and mutability.
* `Copy`, `Move` and `Place` read a local in `a`. Preserve the address
  of the original storage for a place. `Field` projects field `b`.
  `Borrow.b` distinguishes shared, mutable and two-phase borrows.
  Adjustments can overwrite the same register, so read the previous
  value first. `Assign` and `AssignOp` evaluate the RHS before the
  destination place. Write through the place in `a` using value `b`.
* `Join` forwards `a` to `dst`, including exits from arms and loops.
  A `Branch` tests `a`, taking `next` when true and `other` otherwise.
  Lazy branches also initialize `dst` from the left operand. Known
  short-circuit results can skip enclosing boolean tests. Guard failure
  can bypass disjoint character arms. A scalar pattern referring to a
  local character constant uses that constant's own initializer.
* `TestLiteral` compares `a` to the low and high words in `b` and
  `extra`. `TestRange` stores both bounds and the inclusive bit.
  `TestVariant` carries a crate-qualified identity. For local variants
  `b` is the ordinal. A failed test enters the next alternative or
  compatible arm. Exhausting the match without a value traps.
* `Literal` uses `a` and `b` as low and high words. `String.a` references
  the diagnostic spelling in the interned pool. Local unit variant
  constants carry the declaration ordinal in `extra`. Arithmetic uses
  the Arithmetic tag in `extra`.
* `Call` and `Aggregate` read their ordered register indices from the
  QIN5 edges at `first` for `count` entries. Ordinary direct calls omit
  the function item from these arguments. Method calls include the
  receiver. Closure construction reads a range in the capture table
  instead. `Upvar.b` identifies the slot, `extra` gives its use kind,
  and `flags` records the place or value operation. Captures by reference
  must observe subsequent mutations, especially the iterator position
  used to compute byte offsets in `unescape_char`.
* `Return.a` names the result or zero for a unit return. Calls have a
  normal continuation and a cleanup edge to a shared resume instruction
  per body. A divergent call has no successful value path.

## Limits

The [independent oracle](stock.py) runs after the worker. Compare
[terminal control flow](verify.py) at observable call, branch and return
boundaries with separate stock MIR phases. The unit of correspondence
is the source expression and its reachable effects. IR block counts,
temporary slots and pattern decision trees differ. This comparison
cannot establish full equivalence of moves, aliasing, drops, generated
temporaries or all variant tests. The selected stock configuration has
no explicit drop terminator. The builder does not synthesize general
destructor code, solve loans, run monomorphization or emit an object.
A resume terminal models the observed cleanup effect. Only reachable
cleanup edges should be counted.

This compiler targets the frozen module. Copy classification handles the
observed scalar, reference, local explicit Copy and limited standard
library cases. External layout, trait solving and general Copy inference
remain outside this implementation. The exporter lacks a separate
constructor kind for external function items, so the builder reads the
kind from the first rendered definition and keeps its numeric identity.
Some literals also require rendered payloads. Captures of projected
fields, arbitrary tuple rest patterns and unrecognized adjustment forms
are outside this experiment. Passing the screen alone does not establish
Rust language coverage or a Cargo latency gain.

## Comparison scope

The harness joins each stock THIR call to its enclosing expression by
definition and local ID. It links these to stock MIR by source range,
using the callee and argument literals or named bindings to separate
calls with identical spans in generated implementations. Every THIR
call must have exactly one counterpart per MIR stage. The oracle
compares reachable next calls and returns from entries, normal call
edges and boolean switch outcomes with a unique matching source range.
It ignores imaginary edges and records the syntactic continuations of
calls returning `!` separately. Those continuations cannot execute.

Each source-level control branch is checked against its condition
and both destinations, including threaded short circuits and disjoint
literal guards. The verifier also compares source local copy and move
operations by named binding and source span in both MIR phases.
This does not compare the lifetime of every synthesized MIR temporary.
Constructor and variant IDs are checked against the stock THIR tables,
including ordinal checks when materialized. Patterns have explicit
success and failure targets in the lowered graph. The frontier test
does not exhaust all combinations of nested pattern values.

The stock oracle forces MIR encoding for the metadata invocation only.
`cursor::EOF_CHAR` has a THIR body but no MIR dump in either phase.
Drop elaboration has one additional dump for a promoted constant in
`scan_escape`. That constant belongs to the enclosing function.

The reverse comparison accounts for the remaining stock reads of
named locals by operation and binding. Stock uses copies for pattern
tests, read-modify-write expressions, dereferences and captures that
the device represents within larger instructions. Pattern tests are
checked top down for their literal or variant identity, source place,
projection, success and failure edges and arm results. Six post-output
corruptions exercise the comparison, including two distinct local
definitions with equal discriminants. The cleanup control redirects
only the unwind edge of a local call to the same body's normal return
PC. The verifier must reject this valid in-body destination because it
does not resume unwinding. The caller inventory includes closure bodies
passed as callbacks through external generic APIs.
