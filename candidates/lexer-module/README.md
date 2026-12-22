# A single typed module for rustc_lexer

Run `nix-shell --run 'just lexer-module'` on GX10 after preparing
the [pinned compiler pair](../typed-declarations/). The [driver](run.py)
uses fresh QIN5 projections with host expansion, resolution and type
checking. The compiler provider census and injected refusals run
separately. The native worker receives only one trusted typed image.

[Scheduling](schedule.cuh) uses the same lowering, indexed instructions,
reachability and dependency inventory for all 74 bodies. The GPU checks
the roots, closure environments and selected declarations. Iterator and
escape functions share a layout and call graph. Generated methods are
specialized on device and appended to the same ELF. Each body needs
one consumer. There are 71 functions, two compile-time Eq obligations
and a sentinel constant. One function can cover several callback types
via an erased runtime ABI. This count cannot stand in for rustc's
monomorphized instance count.

## Ownership and cleanup

[The resident pass](analysis.cuh) propagates live local reference bindings
backwards over the reachable graph including normal and unwind edges.
It checks conflicting direct loans to the same local at borrow sites.
The selector retains its conservative move and mutable use checks.
A shared borrow followed by a conflicting mutable borrow tests the
new analysis independently of the old mutable-only rejection.
The worker does not infer general region constraints or projected
move paths. Implicit reborrows are outside this direct-loan check.

The [diagnostic solver](regions.cu) separately receives stock MIR
liveness seeds and outlives edges. It solves the point sets for all
73 MIR bodies on CUDA and the CPU, and [compares](regions.py) every
point against stock inferred regions. The constant has no borrow dump.
The reported loan-region points are the memberships of issued loans'
regions. Kills and invalidations would be needed to compute the
active loans at each point. No stock MIR, region seeds or solutions
enter native compilation. Solver timings are outside the worker measurement.

The stock MIR oracle checks built and drop-elaborated calls independently.
The pinned module has no local destructor calls. Built MIR uses explicit
cleanup blocks ending in resume. Drop elaboration forwards unwinding
directly. The device emits [frame information](unwind.cuh) for the 52
handwritten functions and closures with a common prologue. A separate
[client](client.rs) panics in each callback mode after the third mutation.
It checks the payload and Drop sequence, then keeps using the module.

## Limits

The private client receives a native object and two external Unicode
predicates. The second probe links stock Rust for reference values,
a formatting sink and checks of all 19 generated methods. Derive shims
cannot unwind. Internal abort-only assertions and invalid indexing still
trap. Only synchronous callback unwind through the common frames is tested.
No Rust metadata, downstream generic MIR, general panic lowering or
Cargo build latency is established by this experiment. Warm measurements
include both transfers and all native stages. They exclude the host
projection, worker startup, filesystem publication and client linking.
