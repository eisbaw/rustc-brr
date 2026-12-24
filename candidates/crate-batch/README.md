# crate-batch

This candidate keeps one CUDA context alive between rustc processes. The driver
still hands a single packed MIR request to a short-lived executable. The native
client forwards it to the service, which launches the same four
[kernels](../resident-mir/kernels.hpp) as the fresh worker. Each y index in the
grid selects an independent crate. The service reuses buffers and
overwrites active ranges and ELF padding on every submission. It never
caches objects.

## Run on GX10

Sync the tree, run `just pin-inputs` locally and enter the project Nix shell on
GX10. Build `just worker` and `just batch`. Run the following in a shell with a
private temporary directory for the Unix socket.

```sh
session=$(mktemp -d)
export GPU_BATCH_SOCKET="$session/worker"
runs/batchd 4 500 > "$session/events" &
server=$!
until test -s "$session/events"; do kill -0 "$server" || exit 1; sleep 0.02; done
just oracle --worker "$PWD/runs/batch-client"
kill "$server"
wait "$server"
```

Set `RUSTC_GPU_BACKEND` to the absolute client path for an individual rustc
invocation as in [resident-mir](../resident-mir/README.md). Use `batchd 1 0` for
immediate individual submissions. The arguments select 1–16 slots and a
0–100000 µs collection window. This window limits deliberate queuing after
the first accept. A partial client can additionally occupy a read until the
one-second socket timeout. The service accepts only local clients with
access to its owner-only socket. Each connection carries a single request
and echoes a random nonce. A build digest covers both binaries' shared
protocol and compiler sources. Rebuild and restart after changing them.

The client exits unsuccessfully on timeout, missing service, stale version,
identity mismatch or truncated output. Disconnect to cancel the reply.
Already dispatched work finishes without aborting peers. A fatal CUDA error
terminates the service and closes all client connections. Start a new service
in a fresh private directory and rerun failed requests explicitly. No failure
is retried on LLVM.

## Measurement

Sync the pinned fork and prepare the [performance control](../../docs/gpu-experiments.md#performance-control).
On GX10, `just candidate` clones the fork on first use and runs the same stage 1
bootstrap command as the control. Run it in the Nix shell after each fork change.
It requires the release checkout to match the pinned fork before and after the
build. Timing checks the revision, source digest, build settings, compiler,
driver and sysroot against the successful build record.

After advancing the committed GX10 development fork, sync and pin again.
If the performance checkout already exists, first fast-forward its clean
checkout from that fork. Run these commands from the GX10 project root.

```sh
git -C runs/candidate/rust fetch "$PWD/candidates/resident-mir/rust" HEAD
git -C runs/candidate/rust merge --ff-only FETCH_HEAD
just candidate
```

`just batch-test` uses the matched release fork in
`runs/candidate/rust/build/host/stage1` for timing and the development fork for
the independent native oracle. The output directory holds per-request stderr,
objects, manifest, rows and service logs. The first log row records readiness,
initialization microseconds, base GPU buffer bytes and build ID. Subsequent rows
contain nonce, slot, batch width, accept, dispatch, launch, submitted,
download-complete, reply-complete and send success. Timestamps are monotonic
microseconds. The matching client stderr carries the nonce.

Each wave spawns independent rustc processes. The three schedules are one
crate, four concurrent crates and a barrier sequence of 1 → 3 → 1. Five
versions of the pilot vary an arithmetic literal and reuse two crate names.
Each returned object must match the corresponding freshly compiled object
byte for byte. Time starts before submitting the first wave and ends at the
last rustc exit. Between waves the harness saves stderr and verifies output
hashes. The server summaries include the warmup and report accept-to-dispatch
as queue time, including local receipt and validation but excluding any
listener backlog. Launch time covers submission of the four kernels.
The readiness field `gpu_buffer_bytes` includes the permanent input and
arena allocations. Additional scratch grows with batch shape. The last
`GPU scratch bytes=` line in the service stderr is the high-water mark to
add to the base allocation. Both figures exclude context overhead.
For rustc wall time, exclude the first run in each mode per schedule. Report
median wall time and request p95 for 12 balanced trials per mode after a
warmup. The paired reduction compares the four-slot worker with immediate
single submissions on an already started service. Worker startup is measured
separately. These object-only schedules model dependency barriers. Native
Cargo dependency builds and the derive-json prediction in Hyp H-9e518feb
remain separate experiments.
