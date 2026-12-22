# Compiling the lexer's built-in derives

Run `nix-shell --run 'just lexer-derives'` on GX10 with the
[paired compilers](../typed-declarations/) and pinned registry inputs.
The [driver](run.py) builds a CUDA worker and a serial C++ control from
the same sources. One QIN5 submission contains all 74 typed bodies.
Host rustc still parses and type checks the module. The device lowers
the bodies, selects the iterator and specializes the generated
implementations of Debug, Clone, PartialEq, Eq, PartialOrd and Ord.

The [method compiler](method.cuh) checks resolved trait and ADT
identities, inferred argument types, pattern places and field order.
It verifies the compiler's zero-sized field obligations. Two Eq
assertions produce no code. The other 19 methods get symbols in the
same AArch64 object as the 29 iterator functions. The sentinel constant
is used during iterator compilation. This covers 51 bodies in total.
The other 23 have no native code in this experiment.

* [Comparisons](order.cuh) use discriminants, unsigned scalar comparisons
  and direct calls for nested fields. Partial comparison tail-calls the
  concrete total comparison for these ordered types.
* [Debug](debug.cuh) selects each arm, embeds the actual names and emits
  the formatting calls. The [client](client.rs) supplies a generic event
  sink and renders the events through Rust's debug builder. It also
  supplies two Unicode runtime predicates for the existing iterator.
  These shims run when the generated program executes.
* The private ABI uses canonical six-word rows including zero padding.
  The client links the stock library to obtain real reference values and
  checks both formatting styles, cloning, equality and ordering. Each
  executable derive and both iterator entries are trapped independently
  in private executable copies.

Verify the full lowering on a separate CUDA replay against stock THIR
and MIR before and after drop elaboration. The native worker uses one
block per generated body with a single active lane for specialization.
The final merge is serial. Timing includes transfers and excludes host
projection, worker initialization, client builds and oracle probes.
This is a fixed derive vocabulary with an aborting private ABI.
Full Rust trait solving, unwind behavior, stock ABI publication and
whole-library Cargo performance require separate experiments.
