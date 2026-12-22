# Concurrent whole-library compilation

Run `nix-shell --run 'just lexer-wide'` on the prepared GX10 release pair.
The [driver](run.py) builds two fresh worker pairs, an independent
[quality compiler](../lexer-quality/) and the grouped implementation.
The two inputs are evaluated separately. Resolved inputs contain no
local inference answers. Typed inputs include host inference. All use
the same standalone unwind dependency. The selected ABI, language
coverage and metadata limits are those of [LPB1](../lexer-library/).

Eight distinct source revisions change the stopping point in tokenize.
The ninth inserts a conflicting mutable loan. The driver requires eight
distinct stock output streams and separate sealed object hashes. Each
successful submission must reproduce the corresponding single-input
object byte for byte. The mixed batch replaces slot three with the
conflicting loan and compares the rejected owner's diagnostic and span
with the single worker and pristine compiler.

## Timing boundaries

* The [launcher](../iterator-batch/launcher.cuh) owns a private arena
  per unit. It shares one context across GPU policies. It runs each
  unit serially on one stream, independently on concurrent streams,
  or in grouped grids with one x coordinate per unit. These policies
  share [kernel code](schedule.cuh). The CPU uses the same passes in
  a serial loop or a persistent thread per unit.
* Time from admission through terminal completion includes upload and
  output transfer. Setup, read and pinning, projection, file writes
  and metadata are separate. One warmup precedes nine shuffled timing
  samples. Five units arrive 100 microseconds apart for the partial
  group with a 500 microsecond deadline. The report adds observed wait
  to completion latency. Width one uses an identical grid under three
  labels. Small differences there are noise.
* Separate diagnostic replay measures nonempty block intervals. Peak
  counts distinct units whose blocks overlap in time. This gives no
  measure of SM occupancy. A two-unit Nsight Systems replay verifies
  the context, launch widths and copy pattern. Only diagnostics return
  trace records. The warm series returns just one terminal per unit.
* A fresh eight-unit command with no warmup or tracing measures from
  ready inputs on disk through the final verified rlib. This includes
  loading the worker, context setup, copies, scheduling and parallel
  host publication. Run the independent stock consumers afterwards
  and check actual execution of an exported GPU-generated symbol.
  Exchange two valid objects to exercise stale-reply rejection.

These are independently prepared inputs with no Cargo edges between
them. The four-unit Cargo graph in the [service](../lexer-service/)
has one eligible lexer. Use its build time when evaluating that graph.

`first_lower_median` compares the tested widths independently. The
first lower median is not a permanent crossover. Comparisons among
GPU schedules start at two units. In the initial GX10 capture, ignore
the legacy `first_win` field that included width one for GPU comparisons.
Applying the corrected rule gives two for each GPU control under both
policies. At width four the typed streams median is lower than grouped.
The CPU comparison starts at width one and depends on host placement.
The separate replay on cores 5–9 and 15–19 shows no CPU crossover.
