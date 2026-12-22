# Independent executables in one GPU service

Keep the GX10 [program experiment](../compiler-program/README.md) directory,
including its release targets. Use the same release compiler pair and registry.
Rebuild the workers if native sources have changed.

```sh
nix-shell --run 'just whole-worker program-worker'
nix-shell --run 'just compiler-parallel runs/compiler-program-slcz1tnp'
```

The driver generates eight independent variants of the frozen identifier
counter. They use the same crate name, flags and pinned immutable dependencies,
but produce eight distinct GPU7 requests, objects and executable hashes. Each
program runs on three inputs. Every CPU and GPU native executable must match
its own single-request reference byte for byte. Pristine rustc compiles each
source with the pristine dependency and has its own binary reference.

## Comparing schedules

The service owns eight slots with private arenas. Each GPU slot has one
nonblocking stream. The serialization control has the same number of
slots, with a lock around compilation. The indexed CPU backend uses
eight host workers. All series process eight programs in waves of one,
two, four or eight. Each trial includes sending the data and receiving
the output. Input generation, warming and correctness probes are separate.

* Prepared requests start after the Rust frontend, checked MIR and packing.
  A client submits each wave before reading the responses. Measure nine
  paired batches after warmup, with shuffled execution order.
* Source trials launch independent rustc processes using the captured Cargo
  arguments, from source through CPU linking. Three paired batches follow
  warmup. These measure the consumer step with its library available.
  Cargo scheduling, upstream builds and service startup are outside that
  interval. The service record includes time through readiness. Adding
  it to a warm sample estimates startup cost only, since cold compilation
  can also change kernel and cache costs.
* Separate Nsight Systems runs correlate each physical request with
  the worker thread and stream, one upload and six kernels. The histogram
  in `traces.*.concurrency_ns` counts nanoseconds during which that many
  distinct programs had active kernels. Divide entries at two and above
  by the total to obtain overlap during active kernel time. Idle periods
  are excluded. This does not measure SM utilization.

The [grouped lexer](../lexer-wide/) has a different boundary. It can
schedule the same phase over multiple libraries in one grid. Here each
independent program can enter a different phase on its own stream.
Sharing a dependency does not remove the need to wait for its publication.
