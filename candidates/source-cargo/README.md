# Source libraries in normal Cargo graphs

On GX10 in the repository Nix shell run `just source-cargo` after
[building the matched release compiler](../crate-batch/README.md#measurement)
and [preparing the frozen offline inputs](../../benchmarks/README.md).
From the local Nix shell run `just sync pin-inputs` after staging changes.
The command rebuilds the CUDA compiler and socket client. It restores
the Rust fork from the pristine local Git base and distributed bundle,
checks that checkout against the pinned fork and checks the existing
release compiler and sysroot against their build record. This check
reuses the matched release build cache. It does not time bootstrap.

For one ordinary release build on GX10 after setup use

```sh
PYTHONPATH=candidates/source-cargo python3 - <<'PY'
from pathlib import Path
import tempfile
from source_graph import Service, check, graph, FROZEN
from journey import build
root = Path(tempfile.mkdtemp(dir=check.WORKER.parent))
work, target = graph.workspace(root/"trial")
with Service(root/"daemon") as s:
    result = build(root,"clean",work,target,FROZEN,0,s)
    print(result["physical"])
    print(build(root,"noop",work,target,FROZEN,0,s,dirty=set())["physical"])
print(root, s.stats)
PY
```

## Boundaries

* The frozen `compiler` graph uses the actual `unicode-xid` 0.2.6 registry
  [source bundle](../source-unicode/README.md) with its unspecialized slice
  template. The host resolves ordinary Cargo dependencies, frames the
  source files, encodes the resulting device declarations and archives
  the resulting object. The dependent [rustc_lexer](../whole-lexer/README.md)
  still runs the host frontend, optimized MIR production, collection,
  ABI and substitution work before a single indexed GPU7 submission.
  CPU rustc builds the binary, `bench_input` and client-owned generics.
  The two selected libraries use the same context. Expect a dependency
  gap before the second request. The additional Unicode inputs and
  individual traps prove calls to both char predicates. The frozen
  ASCII input alone does not.
* The generated graph in [graphs.py](../whole-batch/graphs.py) makes
  8,192 ordinary Rust calls using function pointers into 16 independent
  [source libraries](../source-rlib/README.md). Their native bodies
  and public interfaces are produced together by SRC2. Each library
  has 512 functions and 2,048 reserved slots. The driver is CPU compiled.
  A Python model checks every value. The separate edit fixture includes
  a private helper in the first crate. The other graph sources and the
  timing graph remain unchanged.
* The service is trusted and local. The [launcher](../whole-batch/resident.py)
  supplies a server path and SHA-256 digest alongside the private socket
  address. It checks the live executable through the PID and /proc.
  Call `Service.check_identity()` before every target reuse, including
  no-ops, and pass the same service's env. The Rust driver checks path
  and digest shape, records both as environment dependencies and tracks
  the server file as well as the client. A socket name change alone
  does not cause rebuilding. A forged or stale launcher environment is
  outside the contract. Keep inputs stable throughout a build. No
  hostile-peer isolation or source-directory change monitoring is provided.

## Verification

[journey.py](journey.py) distinguishes stderr replay from real work using
nonce, request and object fingerprints, Cargo fresh flags and server times.
The frozen binary and public input patches leave registry libraries fresh.
The generated graph edits one private helper, breaks a public signature,
checks both a fork client and a pristine compiler client, then repairs the
caller. The pristine compiler check separately targets its pinned sysroot
and uses the GPU-built changed library alongside stock neighbors.
Each valid edit is compared with independent clean builds. Other controls
reject a deliberately stale interface, omitted dispatch, wrong nonce and
broken client executable. A restart with identical server bytes must be
fresh. A replacement at the same path and mtime must recompile both
registry libraries behind an unchanged socket client.

[measure_source.py](measure_source.py) stores results under
`runs/source-cargo-*/`. Cold lifetime starts before the service launch
and includes shutdown. Cold and disabled comparisons are single diagnostic
observations. Persistent builds use a warm service, eight Cargo jobs,
four slots for generated input and two for the frozen input. They use
fresh targets, an excluded warmup, and ten randomized balanced blocks
against stock and the fork's matched LLVM materialization policy.
Startup and shutdown of the persistent service are reported separately.
Per-process runtime includes launch and output. A 95% upper ratio over
1.05 fails the runtime gate. These two graphs do not constitute a
five-package result or establish GPU-specific attribution.

The Nsight profiles use separate runs. Each matches one input transfer
and the complete ordered kernel sequence per request within one CUDA
context. Object bytes must agree with the serialized control. Overlap
uses simultaneous kernels of distinct requests. Kernel union divided
by that trace's Cargo interval is a duty fraction, not SM occupancy.
Host self-profiles are collected separately. They retain complete
per-selected-crate event label counts and inclusive times from crox.
Nested time totals overlap. Driver logs break out packing, exchange,
declaration decoding, metadata and archive times. The harness rejects
raw-source host body queries and LLVM emissions from GPU-owned libraries.
See Hyp H-b421ee5b for the GX10 measurements.
