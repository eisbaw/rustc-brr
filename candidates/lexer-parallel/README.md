# Parallel scheduling for the typed lexer backend

Run `nix-shell --run 'just lexer-parallel'` on GX10 after preparing the
[native worker's toolchains](../lexer-native/README.md). The experiment
changes scheduling and indexing inside that compiler. CPU rustc still
prepares QIN5, including types and captures. The same three lowering kernels
build the 74 bodies. The private AArch64 entry point still reaches nine
bodies. Both schedulers share the worker runner, instruction selector,
object layout and final encoding. The output must match byte for byte.

## Scheduling

* [visit](visit.cuh) assigns a block to each body. Lanes encode its PC
  successors in a shared table. Each row has up to two ordered edges,
  including the call cleanup edge where present. One warp consumes up to
  16 queued parents per step. Matching and voting discard already visited
  destinations and give the first lane targeting each new child the next
  slot in the queue. The resulting order equals serial breadth-first order.
  Blocks publish a reverse map from each visited PC to its body.
* [collect and requests](index.cuh) process local calls, closures and
  mutable borrows. One warp per body collects compact lists in visit order
  and records extreme use sites and last source positions by binding.
  The request warp visits owners in order, ranking each batch of outgoing
  edges by first use. Dependencies are resolved before the missing-body
  control hides a target. The outer loop over requested owners remains
  sequential.
* [select](worker.cu) launches over the entire PC arena. Only reachable
  PCs in requested bodies enter instruction selection. A move tests its
  binding's site summary. A mutable borrow checks the compact list of
  explicit loans using the last use of each prior binding. This retains
  the restricted lexical policy of the original backend.
* `sizeBodies` distributes validation and fragment prefix sums across 256
  lanes per owner. Each tile combines warp scans with a scan of warp
  totals. Errors retain the priority of the sequential implementation.
  ELF section and symbol layout remains serial. The original parallel
  publish pass resolves the final branches and calls.

The CPU version waits for all lowering to finish before packing. It uses
the same compact representation, visits the queue one parent at a time,
collects the same summaries, and scans PCs in arena order for selection.
Its prefix sum runs serially with the same validation. The baseline CPU
instead traces each owner immediately after lowering, walks each owner's
PC list for selection and rescans the body when checking moves and loans.

## Scope and measurement

Only trusted products of the paired fork are supported. Each packed
range needs at most 4,095 slots including three per dense owner site,
three terminals and the module's adjustment range. The candidate rejects
a requested body exceeding this bound, 64 local dependency sites or 32
explicit mutable borrows. It assumes the observed QIN5 storage partition,
including distinct binding slots for locals and separate operations for
captured values. All native language and ABI restrictions still apply.

The [driver](run.py) compares serial and parallel schedulers on CPU and
CUDA using identical images for the original and edited source. It checks
negative controls, native outputs and symbol traps separately from timing.
Each of three shuffled process groups includes one cold invocation per
configuration and a 12-sample process with the first sample excluded.
Warm samples cover one input upload through the terminal result, including
per-sample clears. Allocation and startup are separate. Nsight traces
measure individual kernels in separate runs. These are compiler region
measurements and cannot establish Cargo speedup.
