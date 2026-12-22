# A stock Cargo caller of a native HIR4 library

On the prepared GX10 release checkout, run
`nix-shell --run 'just analysis-client'`. Use the same dependencies as
[analysis-rlib](../analysis-rlib/README.md), including CUDA, strace and
Nsight Systems. Each run verifies the paired compiler builds and sources,
builds the worker from scratch and prints its fresh directory under
`runs/`. The only library is a local Cargo path dependency. The harness
copies the complete `is_whitespace` function from the checksum-verified
rustc_lexer 0.1.0 package and adds one scalar arithmetic function.
These measurements do not represent the complete lexer.

## Invocation and receipts

The [harness](run.py) generates an offline lockfile and runs frozen
release builds with panic abort, one codegen unit, no incremental
compilation and cross-crate inlining disabled throughout. Pristine builds
use the pinned stock compiler directly. Disabled builds use the release
fork for both units because the default metadata is compiler-specific.

For the other two schedules, [the wrapper](wrapper.sh) selects the
library by crate name. Cargo probes and the client use the stock
compiler. The fork uses the pinned stock sysroot and checks the
HIR4 result before encoding the foreign function declarations and
packaging the native object. The client calls ordinary imported Rust
functions without an adapter. The GPU and indexed CPU paths run the
same supported body analysis. Host projection and metadata encoding,
worker setup and shutdown, and native linking count toward wall time.

Both worker schedules capture the request and response under exclusive
names per build. The harness checks the driver's receipt against the
request and the actual object in the archive, verifies the response
contains that object and checks the scoped symbols in the linked client.
A diagnostic build also records process execution. During verification
it replaces each exported function in a private executable copy with
a trap to confirm that the client reaches it. An independent Nsight
replay checks the recorded CUDA request, kernel sequence, terminal
synchronization and response. These probes are outside the timing runs.

## Timing, edits and failure controls

Six shuffled rounds each use a fresh target per mode. The first is
excluded from the five paired wall-time ratios. Wall time starts
before checking the selected executable's hash and stops on Cargo
exit. It includes the wrapper and receipt file writes on the selected
paths. Worker and driver phase timings are nested. For example, setup
and the resident region are part of worker wall time. This experiment
uses one-shot workers only.

A separate journey for each compiler reuses one target across four
builds. The client counts whitespace matches across all Unicode scalars
and checks two arithmetic inputs. The separate library probe compares
individual scalar results. Adding a second argument to `mix` must break the unchanged
client with E0061. Repairing the client must reuse the newly built
library. The subsequent no-op must reuse both units. Each of the last
two steps requires zero physical worker submissions.

Additional fresh builds deliberately drop the strict selector or use
the wrong sysroot. Both must fail before any worker response or library
publication. A final same-path, same-size and same-mtime substitution
checks the harness's pre-launch executable guard on a primed target.
The guard assumes a trusted local machine with no concurrent changes
during a build. It does not establish that Cargo alone detects such a
replacement. Raw Cargo events, stderr, per-step dispatches, timings
and verified hashes are retained next to `results.json`.
