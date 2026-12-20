# Concurrent requests from independent rustc processes

Run `just sync pin-inputs` locally after staging the sources. Prepare the
[matched compilers and Cargo dependencies](../crate-batch/README.md).
On GX10 in the project Nix shell run

```sh
just prepare
just worker batch flat
just unit-streams
python3 candidates/unit-streams/queue_probe.py
```

The first harness uses Nsight Systems with SQLite export. Keep the
`runs/unit-streams-*/` directory, including `manifest.json`, the trace
databases, captures and raw logs. Require `complete` in `results.json`.
The last command separately records queue estimates in
`runs/stream-queue-*/queue.json`.

## Live service

Use the [batch client's socket, environment and version protocol](../crate-batch/README.md)
with `runs/streamd 2 live` as the daemon, in a private directory. Use
`just batch` to rebuild the client and both daemons. Set `GPU_UNIT_SCHEDULE`
and `GPU_IR_SCHEDULE` on the daemon before launch. The measurement harness
uses block scheduling and lane-parallel interference construction.

The daemon accepts one to four slots. Each owns one native thread,
a nonblocking CUDA stream, completion event, pinned input and output buffers
and the worst-case device workspace. This increases memory use but avoids
per-request device allocation. Threads accept independently from one Unix
socket with a one-second absolute deadline per I/O direction. Disconnects
cancel only a reply. Device work completes before a slot accepts another
job. CUDA failures terminate the service. Start failed runs again in a new
private directory. A missing service or bad response fails compilation.

After binding and listening, stderr gives the process ID, mode, slot count
and total pinned bytes. Cold experiments can start Cargo after this line,
including the time before it and the CUDA initialization in the clock.
Stdout starts with the batch ready line after buffer allocation. Each result
logs nonce, slot, batch width (one), timestamps in monotonic microseconds
(accept, dispatch, launch, submitted, completed, reply), success and Linux
thread ID. SIGTERM wakes idle threads and allows active work to drain.

## Boundaries of the measurements

* Replay modes require exactly one request per slot per round. Both wait
  for uploads before launching. The serial control holds a mutex until
  kernels and the header download finish. The replay input comprises two
  rustc requests with identical symbol names and differing instructions.
  Every reply must match the independent flat CPU object for its nonce.
* A diagnostic trace joins runtime calls to device kernels by correlation
  ID within one process and checks a single context. Each host thread owns
  one stream. Each nonce maps to four launches in thread order. The
  overlap metric counts time covered by at least two distinct requests'
  kernels once, excluding transfers. Only the block schedule has this
  fixed launch count. A separate trace observes natural Cargo submissions.
  A short trace may miss overlaps in other builds.
* The generated wide graph builds four independent libraries. The gated
  graph adds a chain of Cargo dependencies to the same sources. Cargo
  can still pipeline work after receiving metadata. The third graph is
  the [real registry application](../real-rust/README.md). Each build
  verifies empty targets, archive byte parity and native results.
* Warm measurements hold all three services open. Ten randomized,
  reverse-balanced triples follow an excluded warmup. The one-slot and
  two-slot stream services run immediately. The two-slot batch service
  uses a 500 µs collection window. Wall time includes Cargo and linking.
  Throughput counts selected requests per Cargo second. These experiments
  screen the schedule independently of the frozen suite speed target.
* Accept-to-dispatch includes read, validation and any batch wait. It
  excludes pre-accept socket queueing. The separate eight-client burst
  probe measures from immediately before socket setup to accept, including
  connect and scheduling costs. Both clocks use Linux CLOCK_MONOTONIC.
  Discard nonces 1 through 8 (warmup) in each service. Bursts are
  artificial and have no barriers in the live daemon.
