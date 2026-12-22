# Independent iterator compilations in one CUDA context

After [preparing the pinned compiler](../typed-declarations/), syncing
and pinning the inputs, run `nix-shell --run 'just iterator-batch'` on
GX10. The [screen](run.py) builds the original [typed worker](../lexer-iterator/)
and the CPU and CUDA variants of this [batch compiler](worker.cu).

Each unit is a separate library projection. Unit zero is the untouched
lexer. Units one through seven stop iteration when at most that many
bytes remain. Each produces different native code and is checked against
its own stock token stream. A mixed submission replaces the fourth input
with a conflicting loan. It must fail at the stock span and leave the
other seven objects unchanged.

## Measurements

Widths 1, 2, 3, 4, 5 and 8 use the same private arenas for all policies
at a given width. Each trial repeats a real compilation including the
upload and terminal result of each unit. A warmup precedes eleven
shuffled repetitions. The measured clock starts after admission, with
pinned input buffers populated. Projection, file I/O, context setup,
allocation and replay checks are outside that clock. Host completion is
observed by polling terminal events after submission. The partial batches
at widths 3 and 5 simulate arrivals 100 microseconds apart with a
500-microsecond deadline. The report includes observed admission waits
and total per-unit latency for those trials.

* The serial CUDA baseline uses one stream for all units in order.
  The streams policy enqueues each whole unit on its own stream.
  Grouping puts ready units into the same [stage grid](schedule.cuh).
  Each unit occupies one x coordinate, each body or tile one y coordinate.
* Every schedule tests original request validation (suffix 0) and
  [parallel validation](requests.cuh) (suffix 1). The latter checks
  independent declaration roles, then processes one graph frontier
  at a time. Ranking by the first incoming edge preserves the reference
  traversal order. The CPU runs both algorithms sequentially and in a
  pool with one thread per unit.
* A diagnostic replay records device clock intervals for individual
  nonempty blocks. The overlap calculation counts distinct units with
  active block intervals, once per unit at each instant. Lanes indicate
  work assigned within a block. Neither measure is hardware occupancy.
  The extra trace readback happens only after each diagnostic batch.
  An independent Nsight replay checks two units and all policies.

This is throughput for independent, already resolved and typed inputs.
No two are a dependency pair. Actual Cargo readiness, the host frontend,
metadata, the generated program and the final link are separate questions.
