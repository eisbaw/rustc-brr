# Comparing lexer instances

Run this diagnostic on GX10 with a completed lexer-quality tree that still
contains its libraries, compiler paths and invocation manifests.

```sh
nix-shell --run 'python3 candidates/lexer-instances/instances.py runs/lexer-quality-twizhl9u'
```

The Python entry point `run(root)` creates a fresh `instances-*/` directory
below the run root. Its `report.json` retains full mono keys, body identities,
callback edges, controls and unmatched instances. Each invocation writes its
command, status, stdout and stderr. The replay checks the original arguments,
archive hashes and consumer outputs. Both native publications must still
reject a token iterator escaping its input lifetime with E0597.

## Local definitions

A separate pristine THIR dump maps local body IDs to definition paths. The
QIN4 and QIN5 images must agree on syntax and body identities. The diagnostic
compares pristine verbose mono items with the GPU body's original ID space.
Published DefIds can shift, so public entries join by exact path. Private
definitions with no local stock mono item are listed separately. A definition
may be inlined by stock, instantiated downstream, or only needed by one
implementation. These counts do not measure equivalent units of work.

## Callback substitutions

Both unchanged clients compile against each frozen library with
`-Zprint-mono-items=yes -Zverbose-internals=yes`. The client graph starts at
the full enclosing substitution. For `collect` this includes a const value
and its type. For `stream` it includes a closure path, signature, kind and
capture types. These determine the concrete callback and any nested byte
adapter. Each complete specialization must occur exactly once in the stock
mono list. Keys outside the lexer remain in the set differences.

A separate `-Cno-prepopulate-passes` diagnostic emits LLVM IR and must
produce the same mono keys as the ordinary optimized consumer. The checker
resolves direct calls and reified pointers using symbols and the demangled
definition names emitted beside them. It follows stock calls from each
parent through its specialized helper and optional byte adapter to the
concrete callback. It checks the corresponding parent, public entry and
callback pointer in each erased consumer. The negative control exchanges
pointers between distinct parents of the same entry. All marginal counts
stay fixed. Two missing and two unexpected bindings must result.

LLVM can later merge identical callbacks. The optimized check permits
sharing within a single parent and result ABI and records the surviving
symbols' identities. Both collect callers must retain their own pointers,
and exchanging them must fail. All three stream callers inline into
`client::main`, so that check covers target, pointer parent and ABI counts
within main. Exact pre-optimization bindings are checked for both clients.
A matching projection leaves differences in the
literal mono lists visible. It does not prove a complete transitive call
graph, arbitrary generic support or runtime coverage of all instances.
The diagnostic reruns are excluded from compilation latency measurements.

## Device export and independent import

Run `nix-shell --run 'just lexer-instances'` on a pinned GX10 checkout.
The device selects export candidates and threads through jumps and scope ends
after AArch64 emission. LIX1 appends a sparse type dictionary, literal bytes,
per-owner indices and instructions with operand, substitution and capture
records to the same output allocation. The diagnostic uses the fixed
compiler layout and only supports the literal spelling and export selection
observed for this input. It checks accidental corruption of the object and
sidecar before extracting the object. Decode time includes Python checks
and writing the extracted file.

A separate rustc driver imports the standalone metadata and the combined
library for all three builds. Replay the comparison on an unpacked run with
`python3 -B candidates/lexer-instances/validate.py runs/<directory>`.
It checks the inventory and use counts of initialized immutable strings,
the scalar constant, arity including the closure receiver, environment
field types and generic forwarding paths. The downstream traces supply
concrete parent arguments after compilation. Swapping the two adapter
substitutions must fail even when each helper target is preserved.

The normalized instructions are shared by both native entry policies.
They have no verified translation to the stock MIR locals, locations,
unwind scopes or region information. The extracted object uses the existing
CPU forwarding metadata for all import and execution controls. LIX1 never
feeds that encoder. The timings for those controls exclude the separate
inspection and mono-item experiments. Full stock publication remains open.
