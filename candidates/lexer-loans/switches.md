# Comparing lexer decisions

From the checkout, with both GX10 archives extracted, run

```sh
nix-shell --run 'python3 candidates/lexer-loans/switches.py --out runs/lexer-loans-switches.json'
```

The defaults use `runs/lexer-module-3fqri36w` and
`runs/lexer-resolved-p5dqrs5g`. The module needs its original
`lexer/dump/*.after.mir` files for both built and ElaborateDrops. The
script first replays the lexer parity checks and compares the QIN4 GPU
inference and lowering against the QIN5 control. It then compares each
stock decision graph against that lowering, before instruction selection.

## How to read the evidence

Each phase has separate stock and native counts. The JSON retains stock
basic blocks, case labels, native instruction addresses, outcomes missed
on either side, and the paths through each pattern dispatch.

* Boolean branches align by condition span, including the final operand of
  a short-circuit expression and any negations removed by stock MIR.
  The three `while let` result branches consume a pattern outcome.
* For patterns, the comparison follows the projected place back to the
  expression being matched. It checks tuple fields, variant discriminants,
  literals and both inclusive range bounds. Each field is partitioned at
  the test boundaries. The Cartesian product of representatives exercises
  every distinct combination of predicate answers, including `otherwise`.
  Impossible tags exercise static defaults. These are symbolic paths and
  provide no estimate of runtime frequency.
* Starting at entry, returning call continuations and both Boolean
  successors, each walk compares the next call site, condition, match,
  return or unreachable terminator. It also checks primitive arithmetic
  and comparisons, selected constructors, and Boolean literals along
  pattern paths. This distinguishes many arms which converge immediately.
* Each negative control exchanges one switch's first explicit target with
  its default and repeats the walk. The replay fails if any swap escapes
  detection. Other permutations and unobserved values may still differ.

In `advance_token` a later alternative repeats the first tuple field's
`'#'` test. The raw counts retain its unpaired true edge. The normalized
counts exclude it only after checking a proof stored with that decision.
Both tests project field zero of the same `(char, char)` value. Walking
predecessors backwards, including unwind and function entry, the second
test can only follow a miss at the first. Only jumps and projections
intervene, leaving the tuple unchanged. The character therefore differs
from `'#'` whenever the second test runs.

On a hit, both stock MIR and native LIR call the guard. If the guard
fails, control goes directly to the fallback body. The negative control
redirects guard failure to the beginning of the fallback pattern instead.
This adds a path into the second test where the first character can be
`'#'`. The proof must reject that extra predecessor. Normalization covers
only this specific case. The comparison does not establish general CFG
equivalence, data equivalence, or dynamic execution of each edge.
