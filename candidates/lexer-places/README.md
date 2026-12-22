# Native place and loan comparison

Run `nix-shell --run 'just lexer-places'` with the paired GX10 compilers
and current input pin. For an extracted experiment directory use

```sh
nix-shell --run 'python3 -B candidates/lexer-places/mapping.py runs/lexer-places-re7p2dec'
```

The test writes `aligned.json`. Stock dumps and facts are offline oracles.
The compiler receives resolved or typed HIR, including the pinned external
declarations for the resolved policy. The CPU and GPU workers run the same
source. The [runner](worker.cu) tests both an ordinary LPB1 reply and a
single larger reply containing the object and an LPL1 table.

## What the device computes

The [observer](inspect.cuh) runs after native emission, on the same
reachable LIR and within the original CUDA submission. It replays the
stored and temporary loan routines to export active masks, with canonical
per-owner indices for temporary bits. Production scratch has already been
reused. The added records are observational and cannot change code generation.
The comparison checks the object against an uninstrumented build. For an
error the worker must still refuse to write an object.

[Places](places.cuh) carry a local, argument, temporary or capture base,
and ordered projection steps. A closure slot includes an implicit receiver
dereference. A guard marks the tested and bound tuple fields separately.
The original scalar EOF constant has four instructions and no borrow graph.
The current table caps the module at 12,288 reachable instructions,
32 stored and 64 temporary loans per body and eight projection steps per
place. The diagnostic uses a fixed terminal allocation and writes only
the populated prefixes to the sidecar.

## What is compared

1. [Decode the graph](events.py) and compare CPU with CUDA. Compare
   policies by traversing ordered successor edges from each entry.
   Adjustment PCs, type table indices and closure table offsets are
   private to each image. The test compares event identities and active
   sets after remapping. It does not check the complete type dictionaries.
2. [Pair origins](origins.py) by owner, source range, mode and the set of
   next reachable calls. Resolve remaining ties with the actual call
   operand, distinct closure field or direct reborrow def-use edge.
   Stored references become live at the binding. The intervening LIR
   must be a linear path with no other observable effect.
3. [Check places](places.py) against the pristine local names and spans,
   stock borrow RHS projections, capture operands, HIR fields and variant
   definitions. Preserve storage events, including stops on different
   exits. [Check all switch outcomes](../lexer-loans/switches.md) again
   on the executable NLL graph. The raw comparison in
   [locations.py](locations.py) retains unmatched intervals separately.
4. [Compare paths](trails.py) between calls, issues, explicit assignments,
   guard successes and terminal effects. Every intermediate instruction
   has a position in at least one path. Collapse runs of unchanged loan
   states. Require identical sequences of changes and no extra normalized
   paths. Exclude only the artificial normal edge from a diverging call to
   the trap. Unwind still reaches cleanup. A capture or guard creates a
   group of loans together. Check the stock prefix in capture-field or
   guard-binding order. Four guard success edges need a virtual step
   between the last match and binding reads. Check both stock locals first.
5. Associate each stock point with the corresponding native mask using
   the ordinal of its stock state change within the matched interval.
   Reconstruct incoming joins on the full stock CFG, including imaginary
   edges, from the projected outgoing masks. Keep raw stock before and
   after sets and native records. This is a normalized comparison.
   It cannot independently predict the exact instruction within a silent
   run where rustc ends a loan, or establish equality of compiler-created
   storage, all intermediate values or general Rust semantics.

The original comparison includes all executable owners. For edits only
the changed function has an independent stock location comparison.
Negative checks cover the field index, a missing receiver dereference,
swapped same-kind captures, a lifetime interruption, a missing cleanup kill,
all switch redirects and the guard redirect. See the [earlier loan
experiments](../lexer-loans/) for the isolated stock solver and diagnostic
cases. No stock graph or active set is a compiler input.
