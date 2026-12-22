# Offline lexer comparison

Run from the checkout with the GX10 archives extracted under `runs/`.

```sh
nix-shell --run 'just lexer-parity --out runs/lexer-parity.json'
```

The three defaults are `--module runs/lexer-module-3fqri36w`,
`--resolved runs/lexer-resolved-p5dqrs5g` and
`--quality runs/lexer-quality-twizhl9u`. The module needs the pristine
`original/lexer/dump/*.after.mir` files for both built and ElaborateDrops.
The multi client uses closure spans from `candidates/lexer-callbacks/client.rs`.
Keep it at the same revision as the capture.

A successful exit means the checked projections match. Read
`summary.exact_mono_parity` for the separate instance comparison.
Unexpected lexer instance forms, mismatched closure storage, missing local
edges or unmatched evidence fail the replay. The full JSON retains the
multiset differences including non-lexer client and standard library code.

* The QIN4 facts replay is compared structurally with QIN5 and LIR, allowing
  different arena indices. Both quality input images must agree with the
  respective controls on source identities, syntax and numeric declarations.
* Each stock MIR entry and call is compared by the next possible call or
  return on normal paths. Individual boolean outcomes require a unique
  matching span. Unpaired switch block numbers are retained per definition.
  The one promoted constant has separate counts. The fixture has no
  nontrivial drop glue.
* The expected local dependency multiset uses stock THIR calls and
  substitutions, generated trait receivers, and typed field bindings for
  nested Debug. The object comparison walks AArch64 control flow inside each
  symbol and checks direct transfers and closure addresses. Reachability
  starts at all published entries. Dynamic callback destinations remain
  unresolved. Trap reports sample actual execution.
* Printed downstream rustc items are compared at the same optimization
  level. Repeated closure names preserve multiplicity because rustc can
  omit an enclosing substitution from its display. A separate Cargo
  diagnostic at MIR optimization level zero exposes the client-side generic
  shims. Printed mono lists do not supply a complete stock instance call
  graph. These data cannot prove whole-program monomorphization equivalence.

This replay consumes existing evidence only. It adds no compilation or timing
samples to the measured runs.
