# Canonical paths for resolved declarations

The [initial query profile](../../hyp/evidence/E-a4a5d589-08f7-4473-a8ce-7158ca46e4ba.md)
found 386 dependency module lookups inside one visible-parent query.
An ordinary diagnostic tries to use names visible to the user through
reexports. The compiler work queue can identify a method by its defining
crate and definition index. This candidate keeps the same index and uses
the defining path for display by setting `RUSTC_GPU_QUERY_CANONICAL=1`
in the QIN4 producer. The default retains diagnostic spelling.

On a prepared GX10 release checkout, run `nix-shell --run 'just canonical-paths'`.
The script uses the pinned lexer, the measureme tools from
[query-input](../query-input/README.md) and CPU 6. It collects two
separate query profiles and checks the exact emitted bytes against the
timed unprofiled runs. One randomized warm-up pair precedes five measured
pairs. Host preparation includes HIR lowering and image construction.
The wall sample includes writing the file. No GPU work is timed.

The comparison requires unchanged owner, syntax, binding, dependency and
operand tables and checks every method ID against the visible projection
and its QIN3 control. It records every changed display string. External
signature strings remain debug text, unsuitable as stable ABI identifiers.
The experiment does not test clients that compare paths by spelling.
