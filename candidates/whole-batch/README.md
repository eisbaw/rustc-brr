# Concurrent whole Rust compilers on GX10

The fork invokes a small local client per selected crate. One long-lived
`runs/whole --serve` process owns a CUDA context and independent compiler
slots. Every slot runs the same [compiler](../whole-backend/worker.cu)
as the direct worker. A request produces a complete linked input object
or a diagnostic. Nothing is cached across requests except scratch storage,
streams and CUDA events.

## Run

Use the repository Nix shell on both machines. Follow the
[release bootstrap](../crate-batch/README.md#measurement),
[registry prerequisites](../whole-memory/README.md#reproduce)
and [frozen dependency setup](../../benchmarks/README.md). Stage any new
sources before local `just sync pin-inputs`. On GX10 run `just worker batch flat`
after changes to native inputs, then `just whole-batch`. It builds the
worker and client, verifies compiler identities and prints a fresh
`runs/whole-batch-*` directory. The report retains individual nonce rows,
device activities, archive digests, process times, memory, client outputs,
paired observations and bootstrap intervals.

For a single ordinary clean Cargo build on GX10 after setup use

```sh
PYTHONPATH=candidates/whole-batch python3 - <<'PY'
import tempfile
from pathlib import Path
from resident import CLIENT, Service, graph, check, verify
root = Path(tempfile.mkdtemp(dir=check.WORKER.parent))
work, target = graph.workspace(root / "compiler")
env = graph.env(target, "gpu", CLIENT)
with Service(root / "daemon") as s:
    env.update(s.env)
    graph.baseline.invoke(graph.corpus.build_command("compiler","release"),work,env,root/"cargo")
libs = graph.inspect(root/"cargo",target,"gpu")["libraries"]
verify(s.rows(),(root/"cargo.stderr").read_text(),[v["receipt"] for v in libs.values()])
print(root,s.stats)
PY
```

The [frozen graph](../whole-cargo/README.md) still uses CPU rustc
for frontend and metadata and handles concrete lexer MIR on CPU. The
[HIR](../whole-hir/README.md) path still validates the library on the host.
Only [direct source](../whole-source/README.md) bypasses host compiler
sessions, for its limited object-only language. Linking and native clients
are CPU work. This experimental service trusts the local worker and driver.
Use private socket directories and clean targets. Cargo tracks the
selected client, server executable and server identity
supplied by the [trusted launcher](../source-cargo/README.md). Check
service identity before reusing a target, including on no-ops. The build
binds both ends to the same native source digest.

## Request ownership

Each connection carries one 96-byte envelope and the complete original
compiler request. The envelope contains the source fingerprint, a nonce,
three per-request code generation switches, monotonic send time and byte
count. Peer UIDs must match. The client checks envelope identity and
length, then the driver verifies the returned object and request digests.
These checks detect mixups in a trusted process tree. Each malformed
request fails its connection. Fatal CUDA failures stop the process.
SIGTERM stops new work and drains accepted requests. Clients still in
the accept queue can fail if the service is shut down prematurely.

Each of one to eight slots owns a thread, one nonblocking stream, 1 MiB
pinned upload, 1 MiB mapped reply plus counters, and a 16 MiB device
arena. `GPU_WHOLE_LARGE=1` selects 640 MiB per slot for the source and HIR
stress cases. The arena uses aligned offsets, rejects overflow and resets
only after publication. The 1 MiB reply bound includes an 8-byte internal
header. A larger invocation must use the direct worker explicitly.
Programming errors and size failures never trigger fallback. The ELF plan
checks the cursor and clears only the actual object extent on device.
The worker transfers the crate once and writes the final response directly
to mapped pages. It reads no intermediate sizes or IR on the CPU.

The service begins listening before CUDA initialization. A cold trial
starts before the server launch and ends after actual teardown. A warm
trial waits until all slots have initialized. A first warm request can
still incur CUDA lazy loading. `serial` holds one lock around compilation
to disable cross-request overlap. The
[tracer](tracing.py) checks for exactly one CUDA process/context, one
HtoD copy per request and the ordered kernel sequence on the issuing
thread's stream. Intersection durations count simultaneous kernels of
different requests once. Kernel union divided by the workload time of
the same instrumented trial is a duty fraction. It cannot measure SM
occupancy. Queue times include local connection delay and waiting for
serial execution. Fill can be reconstructed from the intervals in each
retained request row. Allocated bytes are reservation sizes. Process
peak RSS, shared pages and device reservations can overlap on GB10.

## Experiments

* The frozen compiler and a separate independent Cargo pair use natural
  submission times. The latter pins unicode-ident 1.0.27 and adler2 2.0.1
  with default features disabled for Adler. It uses GPU4, release O3,
  one CGU, unwind, MIR inlining thresholds 120 and 1000 and a linked
  oracle covering Unicode and incremental checksums. A separate burst
  replay dispatches two captured requests together twelve times.
* A generated Cargo application calls all 8,192 functions in 16 independent
  512-function libraries. It checks every result against a Python model.
  The same source tree runs under stock, matched LLVM and cold shared HIR.
  One preparation and ten balanced rounds use fresh targets, O3, one CGU
  and eight jobs. Matched LLVM shares materialization rules. A stock result
  includes changes in inlining and CPU caller work. Runtime observations
  include process startup and stdout, with one warmup then eleven launches.
* The same seeded model generator supplies raw source files for an
  eight-job object throughput test. CPU rustc explicitly materializes
  native definitions. The GPU driver requires the CPU bypass tripwire.
  One excluded pair precedes ten balanced warm service versus CPU pairs.
  The service stays alive for the series. Fresh objects must match the
  byte digests of the linked warmup in every trial. Linking, verification
  and runtime gates are separate from object compilation. Additional cold
  measurements include startup and teardown.
* The fault gate checks a forged nonce, mixed invalid and valid sources,
  cancellation mid-submission, duplicate GPU6 keys, an oversized GPU7
  switch, malformed framing, option isolation, poisoned buffers, cold restarts,
  CUDA memcheck, synccheck and racecheck. Trap mutations verify native
  control reaches the generated definitions.

All stress results are outside the five-package suite. The direct-source
object path cannot substitute for Cargo metadata or arbitrary Rust. The
strata have different input representations and costs. The original
run predates the [CPU control](../source-flat-cpu/README.md) for SRC1.

## GX10 evidence

[The hardening rerun](../../hyp/evidence/E-71e4e698-235f-4590-9b4a-b84403419eff.md)
on fork `616db92ce` measured 1.448 ms of overlapping kernels for
16 generated HIR libraries and 7.370 ms for 16 direct source files.
Both real library pairs and all serial controls had zero kernel overlap.
The cancellation, duplicate-key and fragment-exhaustion tests passed
through restart, buffer poisoning and the three CUDA sanitizer tools.

The generated HIR Cargo build took 1.887 s cold versus 4.081 s stock
and 1.919 s for matched LLVM. Paired speedups were 2.159× [2.120, 2.226]
and 1.007× [0.998, 1.041] respectively. Generated program latency was
1.238× [0.986, 1.514] stock, missing the quality gate. Source to objects
took 39.97 ms warm versus 653.52 ms for stock with materialized exports,
16.225× [15.795, 16.850]. This excludes Cargo, linking and worker
lifetime. Startup took 309.46 ms separately. One cold source group
including the worker took 486.89 ms. The intervals use ten paired trials
and a 95% bootstrap.

### How much of the 16× came from using a GPU?

The [GX10 repeat on fork `7fbfed3f1`](../../hyp/evidence/E-5b056ec5-95cb-4e51-aaa9-b307eb495874.md)
ran the original 16 files with 512 functions each. Both services used
the restricted source compiler and bypassed the ordinary rustc session.
The CPU and GPU emitted byte-identical objects. A linked consumer
called all 8,192 functions on each warmup. Each measured run had to
reproduce those object hashes.

| Warm source to 16 objects | Median wall time | Paired speedup over pristine rustc |
| --- | ---: | ---: |
| Pristine rustc with materialized exports | 646.76 ms | 1.00× |
| Restricted compiler on CPU | 44.14 ms | 14.81× |
| Restricted compiler on GPU | 39.14 ms | 16.47× |

Switching the restricted compiler from CPU to GPU gave **1.11×**
[1.09, 1.14] across ten paired blocks. The median paired saving was
4.27 ms. Excluded startup cost 288.57 ms on GPU and 1.60 ms on CPU.
The linked experimental consumer was 4,182,472 bytes versus 2,218,032
with pristine rustc. This test excludes Cargo, metadata and linking.
In a [separate generated Cargo test](../../hyp/evidence/E-35ad31e2-8718-41b0-af00-5fda7bb2a31d.md)
the warm CPU/GPU ratio was 1.022× [0.994, 1.041]. The CPU won cold.

To repeat with the pinned release setup and both workers built, run
from the project root on GX10. The Hyp asset contains the exact command
input used in the repeat.

```sh
nix-shell --run 'python3 -Bu -c "import sys;program=sys.stdin.read();exec(program)"' < hyp/assets/ee7082c70abfb50f68f4267afa36abb4b7af4b7e03a01e91dc5effec067e0b9c
```

### Earlier run

[The earlier run](../../hyp/evidence/E-d5446cfe-ae0c-4a04-b1f7-791033e1a009.md)
found 1.49 ms of overlapping kernels in the wide Cargo trace and 7.33 ms
in direct-source translation. Neither natural two-library Cargo trace
showed overlap. A service still removed one CUDA startup on the dependent
compiler workload, from 916 ms direct to 563 ms cold in a single trial.

On the generated 16-library graph, clean Cargo took a median 1.90 s
with the cold service and 4.22 s with stock. The paired median was 2.20×
[2.14, 2.26]. Matched LLVM took 1.92 s, leaving just 1.01× [0.99, 1.03].
The host materialization policy explains most of this result. The GPU
binary took 1.36× [1.10, 1.57] as long as stock to run.

Warm direct source compilation took 40.6 ms per 16-library group against
658 ms for materialized stock objects. That 16.21× [15.82, 16.61] result
excludes linking, Cargo and service lifetime. A separate cold run took
489 ms. Each interval is a paired 95% bootstrap over ten rounds.
