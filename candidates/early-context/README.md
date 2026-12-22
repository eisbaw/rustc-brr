# Starting CUDA while Cargo compiles

Run `just early-context` in the GX10 Nix shell after [preparing the pinned
release pair](../source-confirmation/README.md). With matching workers
already built, run `python3 -B candidates/early-context/run.py` directly.
Look under `runs/early-context-*/` for `finished.json`, identity, policy,
controls, raw samples and results.

This short screen tests H-20a575f1. Each graph gets an excluded warmup
(block 0) and all six orders of the three policies in seeded random order.
Each block starts a different worker for each policy. All use two live
slots and the same eight CPUs.

* **Early** starts Cargo once the listener and process identity are verified.
  CUDA setup runs concurrently.
* **Deferred** waits for the first pending connection before constructing
  the CUDA arenas. A stop signal can wake an unused service.
* **Persistent** starts Cargo after both arenas are ready and runs three
  consecutive builds. Each has a separate clean workspace and empty target.

Generic selects itertools and generic through GPU7 with pass mask 31.
Compiler selects unicode_xid through GPU6 and rustc_lexer through GPU7,
using the whole-Cargo defaults. Other units and final linking run on CPU.
At shutdown, match both physical nonces, input and object fingerprints,
archive members, freshness and executable digests. The controls check a
no-op, then replace the live worker's executable at the same path and
require rejection before reusing that target.

The user clock starts before service construction and identity checks.
`cargo_exit` and `checked` end after the first successful Cargo command
and checked program execution respectively. `total` includes full shutdown
and socket cleanup. For persistence `per_build` divides this entire
interval by three. Preparing fixtures and auditing artifacts are outside
timing. Worker and client timestamps use the same Linux monotonic clock.
`init` spans arena construction including first CUDA use. `ready_to_reply`
ends at the first successful server send, before rustc packages the object.

Compare median paired deferred minus early total time with half the median
deferred initialization interval on generic. Estimate the first cheaper
persistent build count as the smallest positive integer N for which median
fixed setup plus teardown and N times median recurring cost beat N one-shot
builds at their median cost. This assumes steady recurring costs across
builds. Only three-build lifetimes are measured directly.

## GX10 screen on daebd531d

In `runs/early-context-qljxhsuh`, all 60 measured builds submitted both
expected requests and reproduced each workload's executable digest.
Medians below are milliseconds from the user command. The last column
charges the full lifetime per build, including teardown.

| Package | Policy | First request | Cargo exit | First checked run | Teardown duration | Total per build |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| generic | early | 710.7 | 990.4 | 1003.7 | 102.5 | 1106.1 |
| generic | deferred | 779.7 | 1269.4 | 1282.8 | 103.7 | 1387.2 |
| generic | persistent | 954.8 | 1228.4 | 1241.7 | 103.8 | 1141.8 |
| compiler | early | 84.6 | 389.7 | 390.6 | 102.8 | 493.8 |
| compiler | deferred | 85.8 | 468.1 | 469.1 | 102.3 | 574.3 |
| compiler | persistent | 277.9 | 460.1 | 461.0 | 103.3 | 349.2 |

Generic saved 280.1 ms paired against deferred, exceeding the 99.1 ms
threshold. First-request wait dropped from 199.0 to 0.2 ms. The first
request also arrived earlier, so the entire saving cannot be assigned
to CUDA startup. Compiler saved 85.8 ms against a 100.5 ms half-startup
interval. Its first request still waited 124.6 ms with early setup.

Persistence cost about 307–308 ms once per series. The model predicts
it beats early at five generic builds or two compiler builds, and beats
deferred from one build in both graphs. Generic varied substantially.
These estimates apply only to this short screen and compiler policy.
