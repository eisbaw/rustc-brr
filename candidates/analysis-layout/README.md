# GPU layout screen for rustc query dependencies

This replays the [observed dependency projection](../query-schedule/README.md).
The GPU traverses real edges with a synthetic reduction. It performs no Rust
type checking or code generation. Missing producer and cross-thread edges
limit what the dependency waves can say about a live compiler.

Inside the project Nix shell on GX10, run from the project root.

```sh
just analysis-layout runs/query-schedule-qoqhq6eg
```

Supply a different query-schedule run as the positional argument to use
new profiles. To recover the measured input from Hyp D-714d19fb, unpack
the archive under a fresh directory and pass that directory.

```sh
graphs=$(mktemp -d)
tar xzf hyp/assets/db64e326ac6a16a6f2eb55dad4c38b55fc669d165658dbfa7c2b65ddcadb081a -C "$graphs"
just analysis-layout "$graphs"
```

[run.py](run.py) computes stable topological waves on the stock itertools
trace and then on its disjoint union with serde_core. A key combines the
trace path and invocation ID. Mixing these crates simulates simultaneous
readiness. Within each wave, one GPU lane handles each query. A node adds
its observed inclusive duration to the sum of child results weighted by
one-based edge ordinal, modulo 2⁶⁴. This number is only a comparison
value. The CPU reference verifies every result and degree, plus the
ordered child ID stored for every edge. Removing a dependency from a
real row must trip the check for every layout on both graphs.

* [Indexed](indexed/graph.cuh) keeps a dense 16-byte row with a duration,
  edge offset and count, followed by 32-bit child IDs.
* [Pointers](pointers/graph.cuh) uploads those records and then creates
  direct device pointers to child results. Pointer storage is separate
  from the returned edge IDs and is rebuilt on every submission.
* [Tiled](tiled/graph.cuh) transposes each group of 32 rows into separate
  fields and pads dependency columns to that group's maximum degree.

Each run creates a fresh `runs/analysis-layout-*` directory. The CSV
contains 13 shuffled rounds after an excluded warmup. `wall_us` runs
from packing the canonical dense rows and edge IDs into pinned memory
through upload, output reset, pointer fixups if applicable, all wave
kernels, result download and synchronization. This starting representation
favors indices. Common JSON decoding, numbering, wave discovery, allocation,
context initialization and validation are outside the timer. Event times
include host scheduling gaps and omit the final download, which is included
in wall time. Device bytes count simultaneous input, auxiliary pointers,
results and edge witnesses for the active layout, excluding allocator
rounding, driver state and buffers reserved for the other candidates.

The GX10 screen in `runs/analysis-layout-6gv7kfnq` ranked dense indices
first on both inputs. Use them as the first native analysis control and
retain pointers as the nearest mixed-batch competitor. Recheck if the
compiler constructs its graph on device or repeatedly reuses bindings.
