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

Prepare a separate performance build on GX10 from the clean pinned fork.
Use the same Nix shell as the control. First restore the pinned fork
with `just setup` in the source checkout. Run the following in a fresh
destination after syncing the fork to GX10.

```sh
git clone --no-local candidates/resident-mir/rust runs/candidate/rust
git -C runs/candidate/rust remote set-url origin https://github.com/rust-lang/rust.git
PYTHONPATH=tools python3 - <<'PY'
import control, subprocess
root = "runs/candidate/rust"
if control.output("git", "rev-parse", "HEAD", cwd=root) != control.output("git", "rev-parse", "HEAD", cwd=control.FORK):
    raise SystemExit("unexpected candidate")
subprocess.run(control.BUILD, cwd=root, check=True)
PY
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
