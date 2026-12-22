# Loan flow in the native lexer

Use the GX10 Nix shell with the pinned compiler pair. Each recipe prints
its fresh experiment directory. The programs assume trusted, locally
generated inputs for the pinned rustc_lexer and sysroot.

| Recipe | Boundary |
|---|---|
| `just lexer-loans-native` | Compile from resolved or typed HIR, record timings and inspect the resulting Rust libraries with stock clients. |
| `just lexer-loans-alignment` | Untimed comparison of active sets from the native typed pass with an independent stock NLL dump. |
| `just lexer-loans` | Solve the original stock graph on CPU and CUDA. This diagnostic consumes stock facts. |

## Compilation

The [native trial](native.py) uses the register-optimized LPB1 compiler.
It checks both schedules, identical code across policies, exact primary
diagnostic ranges, absent rejected objects, and a fresh stock import
with a trap in the actual native function. Timings for the native region
include upload and the terminal result. Report projection, publication,
downstream compilation and GPU initialization separately.

Within the existing obligations kernel, each body gets a CUDA block.
[Stored references](../lexer-module/analysis.cuh) use one bit per binding
with forward issuance and backward demand. Their intersection at an access
limits conflicts to live borrows. Reborrowing through a mutable reference
retains ancestor loans. Demand follows a receiver to the consuming call.
Sibling and ancestor accesses can still conflict. One bit represents all
iterations of a binding, with demand stopped at its definition.

[Temporary references](../lexer-module/temporary.cuh) include call operands,
reborrows, closure fields and match guards. One lane propagates each loan.
The block reuses storage from the binding solver. A short-circuit exit can
skip the final guard branch, so flow stops when leaving the guard subtree.
Shared dereferences, implicit borrowed guard bindings and promoted literals
are handled for the observed forms. The separate [opaque output
check](../lexer-module/assembly.cuh) follows a moved reference capture into
the returned iterator. Private status 10001 represents rustc's unnumbered
lifetime error. Code 95 remains unsupported.

These rules cover a restricted set of places and call signatures. Limits
include 32 stored and 64 temporary loans per body, eight pending alternative
edges per temporary, no general returned reference propagation, limited
two-phase handling and no arbitrary destructors or move paths. The current
rmeta publisher still relies on CPU-authored forwarding MIR.

## Independent comparisons

The [observer](observe.cu) replays the same typed lowering and loan routines
without producing an object. It returns issue records and active masks,
including temporary observations after a rejected stored borrow. The
[offline comparison](compare.py) decodes both CPU and CUDA masks by origin,
since lane order can change bit numbers. The unchanged module uses pristine
THIR identities. For edits, only the changed function is compared by name
and unique call spans. A failing borrow can prevent a stock THIR dump.

Compare the multisets of owner, source range and loan kind, including
multiplicity. Compare active sets at calls after early kills, and the other
live loans at each issuance. Sibling closure captures and guard bindings
issued by a single native operation are grouped. These are observable
checkpoints. Repeated source ranges can obscure swaps of same-kind loans.
Counts of other stock statements and native instructions are reported
separately. Full location and place identity remain unproven.

The [switch comparison](switches.md) uses archived LIR and stock MIR for
both phases. The separate [stock replay](run.py) accepts original point
seeds, subset edges, CFG, issuance, overwrite and invalidation events.
It solves regions, applies scope kills and propagates loan sets. Compare
entry and exit masks at every stock point, then remove scope kills as a
negative control. These facts never enter the production submission.
