# Clean Cargo replay on GX10

Start with a clean clone of the parent revision on GX10, without recursive
submodules. Set `LEXER_CACHE` to the absolute path of the prepared
[release pair's runs directory](../../docs/gpu-experiments.md) if it differs
from `$HOME/topics/rust_gpu_accel/runs`. The offline registry must already
contain the frozen dependencies. From the new checkout run

```sh
nix-shell --run 'just lexer-replay'
```

The recipe fetches the pristine base locally, verifies the Rust bundle and
runs `just setup` to restore the gitlink. It verifies source fingerprints,
release compiler builds including sysroots, and the frozen workload before
building new workers and launchers. It records the clean checkout and repeats
the source check after the last consumer runs. It never writes to the
reference builds. All targets and outputs are local to the new clone.

## Timing

The stock compiler and disabled fork run without a wrapper. Both native
policies use the [same client and drivers](../lexer-service/) for fresh
and persistent measurements. Each fresh launch starts just the selected
worker and its two rustc processes before Cargo. Startup through readiness
counts toward build time. Service shutdown and correctness probes happen
after Cargo exits. The steady pool starts one worker for each device and
keeps one driver pair per policy and device. Each trial uses the same
driver topology for the selected request. Startup of the steady pool,
preparing external declarations, and building a reference dependency pin
are reported separately. The pin step itself includes a control Cargo build.
These are installed-service comparisons with warm OS and package caches.

Each group uses distinct empty targets, one warmup, then three randomized
paired repetitions. Program timing is separate. Only the lexer uses the
service. The [grouped experiment](../lexer-wide/) measures independent
units which are unavailable in this graph. The original generic and
ownership parity checks remain open. See [the metadata boundary](../lexer-library/)
and [independent imports](../lexer-instances/instances.md).

The edit test primes each mode in a new target before the same semantic
edit. Each incremental rebuild is checked against a clean build of that
edit, including the native object and observed program outputs. The API
failure, repair, no-op, crossed object and prohibited query controls run in
the same persistent session. The two independent generic clients use copies
of the Cargo archives. The downstream builds and probes are untimed controls.

Use `python3 candidates/lexer-replay/summarize.py runs/<directory>/results.json`
to recheck paired samples and recompute ratios.
