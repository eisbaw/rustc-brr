# GPU experiments

[Research aim](../RESEARCH.md) · [PRD and experiment protocol](../PRD.md) · [Candidate designs](../candidates)

The rustc fork can produce native AArch64 code on the GX10 GPU. The
full Rust compiler port and the 10× clean Cargo target remain open.
The first milestone is 2× on the frozen five-package suite.

## Running the source-to-executable experiment

On GX10, after preparing the compiler pair and pinning the inputs, run
`nix-shell --run 'just executable-cargo'`. The experiment builds eight
independent binaries from generated Rust source. Each process sends its
crate name and source once. CUDA resolves calls and writes final Linux
AArch64 executable bytes. Only this experiment uses the small syscall
runtime for argument count and decimal output. It supports a restricted
grammar, has no external crates, and skips the system linker.

Use `just source-executable` for direct compilation and `just source-scan`
for distributed declaration indexing. With `just target-discovery`, the
first two source-free toolchain queries populate a private cache per
compiler service. Application code is rebuilt in each empty target.
Compare the two schedules with shared discovery to isolate the GPU
contribution. The [GX10 measurements](../hyp/evidence/E-9fab244c-eb07-45c0-b85f-539352a57b40.md)
separate cold startup from persistent builds. Stock rustc uses its own
optimizer, standard library and linker on this graph.

Run every recipe inside the development shell. `just executable-device-audit`
checks memory access and a deliberately misdirected call. For offline
timing verification, pass the unpacked executable-cargo, source-scan and
target-discovery evidence directories to `just executable-audit` in order.

## Building a whole lexer library

[Whole-library compilation](../candidates/lexer-library/) now handles the
74 bodies of the pinned rustc_lexer 0.1.0 dependency in one submission.
Stock Rust can consume the library, specialize generic callback wrappers
and run the four-package compiler example. CUDA emits the AArch64 code,
including the Rust ABI entries. The CPU still parses and resolves,
constructs forwarding MIR, writes metadata and builds the other units.
Only the resolved path does local inference on the GPU. Loan checking
and generic specialization differ from upstream rustc.

[Register forwarding](../hyp/evidence/E-511213e7-94db-4555-b2c8-bf6c0cd7e74f.md)
reduced the generated scanner's runtime from about 5.2 to 2.0 times
stock time. These builds used a single GPU-eligible crate. See the
[measured controls](../TESTING.md#whole-lexer-library-controls) for the
build, program and diagnostic comparisons.

[The resident service](../hyp/evidence/E-64bfd706-1133-4fce-aab3-eb68b09899a3.md)
reuses compiler processes and the GPU context. In three pairs of clean
release builds, median paired speedups over stock were 1.51× with
resolved input and 1.49× with typed input. The same algorithms on CPU
reached 1.57× and 1.51×. The reference build with fresh processes and
a Python wrapper reached 0.43× on CUDA. These data show no advantage
from GPU placement. The warm series excludes startup and dependency
pinning. Neither the 2× build nor the program runtime target passed.

## Earlier iterator-only compiler

The [fused compiler](../candidates/iterator-fused/) takes resolved Rust from
the frozen `compiler` package's lexer dependency. One upload starts
local inference, closure analysis, lowering, checks, optimization and
ELF generation on CUDA. A single terminal transfer returns the object.
The [inference experiment](../hyp/evidence/E-3be23011-6fdd-424b-87c9-b3a1bbb65be5.md)
checked 29 callable definitions, a constant and 192 calls. This earlier
worker rejects a whole-library request at the generated formatting
method with owner 129.
Host rustc retains parsing, expansion, resolution, the ABI adapter,
Rust metadata and the other crates. The CPU links the executable.

[Three paired trials](../hyp/evidence/E-098b6365-ff5d-4f0c-9e1d-15c08f2ecabd.md)
used clean targets for the one frozen package. Times are medians.
Speedups are medians of the within-trial stock to CUDA ratios.

| GX10 build | Stock rustc | Same algorithm on CPU | CUDA | Paired speedup |
|---|---:|---:|---:|---:|
| Including service startup | 379 ms | 337 ms | 530 ms | 0.72× |
| Reusing services | 385 ms | 271 ms | 296 ms | 1.19× |

Separate tool construction and a 465 ms dependency fingerprint check
preceded these builds. In the warm series, GPU work took 3 ms of a
78 ms lexer invocation. The host metadata and adapter compiler took
42 ms. The [placement pass](../hyp/evidence/E-4274878b-49e1-493d-892e-dcfab5a168b2.md)
cut generated program time by 62% against the previous backend. In the
fused run the program still took 1.88× stock time, above the 1.05 limit.

[Eight independent typed inputs](../hyp/evidence/E-3c0c0263-106c-4f25-91e5-d1e754e44496.md)
compiled in 1.60 ms using grouped stages, versus 6.82 ms serially with
the same parallel validation and 2.37 ms on eight CPU threads. Device
block intervals overlapped on all eight inputs. This measurement starts
after host type checking. The Cargo build above has one eligible lexer
unit and cannot exploit that ready width.

## Other native compilation paths

* **[Rust source to ELF](../candidates/whole-source/README.md)** takes a single regular source file and a crate name before rustc opens a compiler session. GPU threads tokenize the file, parse function bodies, resolve names, run limited type and borrow checks, build and optimize MIR, allocate registers and emit a relocatable object. This entry emits an object for a restricted Rust subset. A CPU linker builds the native consumer.
* **[Rust source to rlib](../candidates/source-rlib/README.md)** uses the same restricted source language. GPU-generated typed symbols supply the host rustc metadata encoder with declarations. The host writes dependencies, metadata and archives. Stock Rust clients import functions normally.
* **[Source libraries under Cargo](../candidates/source-cargo/README.md)** compile the unchanged [unicode-xid](../candidates/source-unicode/README.md) crate from source and an unspecialized slice template, alongside an indexed MIR submission for rustc_lexer. A second graph builds 16 libraries from raw Rust through normal Rust imports. Separate [generic fixtures](../candidates/source-types/README.md) exercise GPU instance discovery, closures and enum layout.
* **[Real Cargo dependencies](../candidates/whole-cargo/README.md)** use one indexed upload per selected library. The GPU specializes [unicode-xid](../candidates/whole-instances/README.md) templates and generates all native items for that dependency and [rustc_lexer](../candidates/whole-lexer/README.md). CPU rustc still owns the frontend, host checks, layouts, mono-item inventory, concrete lexer MIR, metadata, other crates and linking. Unsupported selected inputs fail compilation.

A [shared worker](../candidates/whole-batch/README.md) runs independent requests in a single CUDA context. The measured lexer depends on unicode-xid. The worker must respect that dependency.

On the pinned release pair, a [pristine Rust caller](../candidates/stock-whole/README.md)
can import both GPU-built libraries with an explicit ABI selection.
[GX10 trap probes](../hyp/evidence/E-730ca6e9-1748-4afb-b324-50124dbc2159.md)
confirmed execution of three GPU-generated functions and a separate
client-side specialization of `unescape_str`. Building both libraries
and linking the client in three sequential compiler invocations took
901 ms with two fresh GPU workers versus 339 ms for stock rustc.

The [frozen compiler package](../candidates/stock-graph/README.md)
builds with pristine downstream rustc and the same two native libraries.
In [two short screens](../hyp/evidence/E-0e1ac76a-c93b-4461-ba11-08e67c071267.md),
a live GPU service reached 1.31× and 1.12× stock build speed.
Cold shared builds reached 0.71× and 0.56×. The two libraries never
overlapped. The CPU worker completed the same passes in less service
time in both screens, with byte-identical linked programs. On core 6,
the native program took 8.57 ms for 2,048 input copies versus 1.92 ms
for stock, including process launch.

On eight independent generated libraries, [GX10 kernel traces](../hyp/evidence/E-5b9e298b-b55e-47ab-8e36-9d314792790b.md)
showed work from eight crates running concurrently at peak on the first
build and three on each of two subsequent builds. Serial execution peaked
at one. Kernel intervals covered only 0.25% of total Cargo time in the
concurrent runs. CPU rustc supplied optimized MIR for these libraries.

## Performance candidates

The earlier native compiler cuts have reached executable graphs in
the real lexer. The table separates CUDA work from compiler launch
and complete Cargo builds. None has demonstrated the 2× build target.

| GX10 region | CPU comparison | CUDA | Scope |
|---|---:|---:|---|
| [Parallel typed escape compiler](../hyp/evidence/E-be3eaed5-f0d2-45ba-91dd-428a9d6691fc.md) | 0.44 ms | 0.60 ms | Warm worker, nine definitions |
| [Resolved escape compiler](../hyp/evidence/E-94a62fdf-04a0-4fcb-ba01-dddea428a1f8.md) | 0.24 ms | 1.74 ms | Warm worker including inference, nine definitions |
| [Resolved input through object](../hyp/evidence/E-94a62fdf-04a0-4fcb-ba01-dddea428a1f8.md) | 34 ms | 335 ms | Fresh compiler and worker, private ABI |
| [Typed token client](../hyp/evidence/E-70bbf7f3-bc10-428e-9b06-689c505f8130.md) | 410 ms stock | 802 ms | Cold clean Cargo, 27 definitions |
| [Same client with persistent context](../hyp/evidence/E-70bbf7f3-bc10-428e-9b06-689c505f8130.md) | 405 ms stock | 539 ms | Clean Cargo excluding 203 ms GPU startup |

The [earlier entry](../candidates/lexer-infer/README.md) starts after
resolution. CUDA performs bounded inference and closure capture for
`unescape_char`. Its CPU comparison runs the same algorithm on one
core. It rejects most other roots. The [typed route](../candidates/lexer-packing/README.md)
keeps inference on the host. A [faster export](../hyp/evidence/E-0c8ba15a-8fc8-4f8d-b4bd-f9784814a0fa.md)
reduced preparation from 30.0 to 24.3 ms. CPU rustc still spends about
49 ms producing an input image from a fresh process.

The [token client](../candidates/lexer-delivery/README.md) imports
`first_token` through stock rustc. Host code handles the Rust types,
derives, ABI conversion, Unicode dependency, metadata and archive.
In the persistent series the matching CPU compiler took 540 ms.
The linked program took 19.8 ms versus 2.0 ms stock for 1,024 passes
over 71 inputs. This separate client excludes `tokenize` and the
rest of the full library API. The fused experiment adds the iterator
needed by the frozen program.

The [resolved HIR experiment](../candidates/query-input/README.md) exports all
74 bodies of the frozen `rustc_lexer` before local type checking.
Preparing the 493,691-byte image took a median 6.022 ms in the development
fork. A warm upload took 10.080 µs. Neither measurement includes GPU
semantic analysis.

The [resolved](../candidates/resident-analysis/README.md) and
[typed](../candidates/typed-analysis/README.md) paths attempt native analysis
before rustc builds local MIR. Only the typed path takes host type-check
results. Both can emit native objects for reduced programs. Both still
reject the full lexer before producing a Rust library. The
[Cargo edit experiment](../candidates/analysis-journey/README.md) records
the failed builds and verifies the absence of partial artifacts.

The [single-session projection](../candidates/typed-declarations/README.md)
combines typed syntax, declarations and indexed closure captures.
On the frozen lexer, [GX10 host preparation](../hyp/evidence/E-9cc47a47-3249-4eec-aa97-e353f8ec5049.md)
took 30.1 ms in a 57.3 ms process. Two separate exports took 39.0 ms
of preparation in 90.4 ms combined. These measurements end before
device execution. Stock THIR independently confirmed the eight captures
and 2,159 expression types with corresponding scopes.

The [typed control-flow compiler](../candidates/lexer-mir/README.md)
then lowers all 74 bodies on CUDA, with one block per body.
The [GX10 comparison](../hyp/evidence/E-aeb75b1c-a8b4-45c0-b7b0-a26d968224db.md)
matched 417 stock call targets and 646 next-event checks in each of
two MIR phases. Warm lowering including upload and graph return took
362 µs versus 205 µs for the same algorithm pinned to CPU core 6.
The comparison ends at a typed control-flow graph. It covers named
source reads and selected effects, leaving compiler-generated storage
lifetimes and general destructor handling unverified.

The [native typed compiler](../candidates/lexer-native/README.md) carries
the graph through instruction selection and ELF assembly on CUDA.
[GX10 execution probes](../hyp/evidence/E-d3614b8a-5114-43bc-a175-da399bc82f91.md)
reached all nine local bodies under `unescape_char`, including two
closures. A stock Rust caller using a private C entry point matched
40 inputs before and after a source edit. CPU rustc still supplies
types. Full library emission stops at `EOF_CHAR`. The worker produces
no Rust metadata. From one typed upload through the final result,
warm compilation took 3.31 ms versus 0.357 ms on one CPU core.
The one-shot GPU worker took 301 ms in addition to the 58 ms host
projection. Running 2,047 copies of the input set took 8.76 ms
including process startup versus 0.98 ms with stock code.

The [borrowed aggregate candidate](../candidates/borrowed-aggregates/README.md)
compiles all seven methods and the constant in the unchanged release
`cursor.rs` module. [GX10 execution](../hyp/evidence/E-23be38d7-9511-4598-b641-e8623df7249c.md)
matched stock Rust through a private AArch64 adapter. The GPU lowered
eight bodies concurrently with one active lane per body. Warm compilation
from resolved input took 160 µs on CUDA and 3.5 µs on one CPU thread.
This candidate rejects 66 of 74 bodies in the whole lexer, starting at
`fmt`. It produces no Rust metadata.

The [resolved declaration projection](../candidates/resolved-declarations/README.md)
retains the written syntax and competing declarations needed for all
[234 observed method calls](../hyp/evidence/E-e9b4269b-32b0-4226-9f13-cfe49a6ee2ed.md).
The typed control verifies candidate coverage after capture. Choosing
those methods on the device is separate work.
[Printing defining paths](../hyp/evidence/E-3d65af43-a041-496e-8506-6e7ec14ce84d.md)
avoided looking up reexports and reduced preparation time by 41.8%
in a paired comparison on one GX10 core.

The [resolved library prototype](../candidates/analysis-rlib/README.md)
now produces a Rust library for a narrower case. Stock rustc imported
the original `is_whitespace` function and a scalar arithmetic function.
The host prepares HIR, encodes safe Rust-ABI foreign declarations and
packages the device-generated object. [Cold library compilation](../hyp/evidence/E-1b5a1217-78ba-465b-96ec-0ebe8b2d817a.md)
took 559 ms on CUDA, 46 ms on the same indexed CPU compiler and 26 ms on
pristine rustc. Setup alone took 367 ms on CUDA.

A [stock Cargo client](../candidates/analysis-client/README.md) imported
both functions, caught a breaking signature edit and reused the library
after a caller repair. Across [five paired clean builds](../hyp/evidence/E-0559509c-4942-44c5-a4aa-16555b6a2097.md),
median wall time was 710 ms with the one-shot GPU worker, 183 ms with
the indexed CPU worker and 161 ms with stock Rust. The
[full four-crate graph](../hyp/evidence/E-e0c7fb3a-8014-4c66-ac26-f237cb08638d.md)
still fails on this path before the worker receives the Rust 2018 lexer.

On the [rejected lexer](../hyp/evidence/E-e2b89060-4a62-409c-aa1c-6505fbf82137.md),
graph construction and solving took 80% of typed kernel time. On a
[successful 192-function input](../hyp/evidence/E-568ab012-f577-47d4-af18-9c93c4d5f451.md),
serial ELF layout took 96–97% of kernel time. Both paths used one upload
and no intermediate CPU callbacks. During lowering,
[all 192 function intervals overlapped](../hyp/evidence/E-e7609a94-ec4d-4e05-bc7b-53de3c549f0e.md)
for about 70 µs. Only one lane per block performed that work. The
resolved GPU compiler took 5.73 ms from upload through publication,
versus 1.07 ms for the same algorithm on one CPU thread. These timings
exclude rustc input preparation and GPU startup.

Replacing serial validation and layout with a
[parallel scan](../candidates/parallel-object/README.md) cut the warm
192-function GPU region from [5.70 ms to 211 µs](../hyp/evidence/E-12d30012-cfe3-4131-91d9-3a5e26bec4fb.md)
in a fresh comparison. The indexed single-thread CPU took 522 µs.
An [eight-thread CPU control](../hyp/evidence/E-f29ad74b-110b-451d-98f4-46bb2069292b.md)
won all five paired trials at 131 µs versus 210 µs on CUDA. These are
generated functions. The small identifier classifier still lost to
one CPU thread, and the cold GPU process lost to pristine rustc.

The [five-package release repeat](../hyp/evidence/E-61bdd16b-8353-49d2-adea-d5881286d856.md)
used the existing source and optimized MIR paths. On GX10 it measured
0.637× stock build speed with a cold worker and 1.099× with a persistent
worker. The `generic` executable ran 18.6× slower in the persistent
comparison. Separate development activity overlapped some samples.
Excluding affected pairs and repeating the two missing comparisons gave
0.638× and 1.094×. Both build and program quality fell short of the gates.

The [source query compiler](../candidates/source-queries/README.md) resolves
forward calls and evaluates chains of private Rust constants on the GPU.
On eight generated libraries, clean release builds with a warm worker
took 212 ms on GPU, 211 ms on the matched CPU implementation and 502 ms
on stock rustc. Cold GPU time including shutdown was 633 ms. Stock
produced a smaller and faster executable. This screen is separate from
the five-package comparison.

On the frozen generic package, [eight frontend jobs with GPU7](../hyp/evidence/E-7869b21c-f4c4-4138-96e1-55334dbee52b.md)
reduced clean build time from 1,063 ms to 611 ms. The same indexed
compiler on CPU took 619 ms. Both produced an executable about 17.7×
slower than pristine. A [separate comparison](../hyp/evidence/E-bd242ebe-556d-446e-8c53-7aa6818916ac.md)
kept GPU7 on `itertools` and used LLVM for the executable. That build
took 649 ms versus 652 ms for matched LLVM, with execution near stock.
Each screen used two fresh targets per setting after warmup. These
results provide little evidence for a GPU-specific build improvement.

The [register allocation experiment](../candidates/native-quality/README.md)
reduced inner loop time by about 23% on this package. In a separate
[matched release comparison](../hyp/evidence/E-d264774d-0a36-4a5f-a9f3-199b3862f087.md)
the revised executable still took 14.65× as long to run as stock.
Median clean build time changed from 664.5 to 663.5 ms.

The [rustc query profiler](../candidates/query-schedule/README.md) measures
how much build time is available to accelerate. In a recorded schedule,
making analysis through emission free for just `itertools` would leave
264 ms to replace it and still halve the generic build. Doing the same
for just `serde_core` saved zero time on the derive-json critical path.
In [replay of the observed dependencies](../candidates/analysis-layout/README.md),
dense indices minimized total time on both graph sizes.

The [GX10 performance screen](../candidates/performance-screen/README.md) crosses
two ways to address compiler data with four ways to schedule translation units.
The [pointer variant](../candidates/unit-pointers/fixup.cuh) resolves device
addresses after upload. The indexed version computes them from offsets.
The [pipeline runner](../candidates/unit-pipelines/queue.cuh) uses one serial
stream or independent streams. The [stage scheduler](../candidates/unit-grids/stages.cuh)
uses a single grid per stage with either padding or a compact work list.

| Ready GPU7 inputs | Serial | Separate streams | Padded grid | Compact grid |
| --- | ---: | ---: | ---: | ---: |
| Three independent units | 1.542 ms | 0.901 ms | 0.870 ms | 0.915 ms |
| Five mixed units | 2.640 ms | 0.955 ms | 1.182 ms | 1.183 ms |
| Five units repeated four times | 11.383 ms | 2.546 ms | 2.031 ms | 1.905 ms |

These are [warm indexed backend medians on GX10](../hyp/evidence/E-da1028cc-5834-44dc-8bd3-07305cf0e65a.md).
With five mixed units the device-pointer version took 0.971 ms using
separate streams and 1.203 ms using the compact grid. Each batch
starts with prepared MIR and returns native objects. CPU rustc still prepares
the inputs. Some of these units depend on others in the same batch, which
limits real concurrency. In separate clean Cargo builds the worker saw no overlap across
24 GPU submissions. Dispatch a lone ready unit promptly. Try stage grouping
when many units are already waiting.

In the [short Cargo screen](../hyp/evidence/E-6b180786-62d7-4926-bfee-faea0ff032ed.md),
four frontend threads reduced the median clean generic build from 983 to
800 ms on the CPU fork. With the same four-thread frontend and ranking
policy on both schedules, the matched CPU backend took 757 ms end to end
and the GPU took 766 ms. Each estimate uses only two fresh targets and
excludes worker startup.

The [live stage service](../candidates/stage-service/README.md) grouped
up to five independent crates in a single grid. Across three
[clean builds per policy](../hyp/evidence/E-5d5fbda1-eb21-4de5-b86c-e5a6767f23c6.md),
compact grids took a median 793 ms, immediate streams 810 ms and
serial dispatch 789 ms. The two GPU submissions on the `generic`
dependency chain never overlapped. This screen gives no reason to
delay isolated requests by default.

[Starting CUDA alongside Cargo](../candidates/early-context/README.md)
saved a paired median 280 ms on `generic` and 86 ms on `compiler`
against starting at the first request. The [experiment](../hyp/evidence/E-00e2dcd7-da10-4324-9a37-a0dc16015db4.md)
included execution and shutdown. On `generic` the first request also
arrived earlier, so the 280 ms includes other timing differences.
Across six sessions of three clean builds sharing a context, median
time per build was 1,142 ms on `generic` and 349 ms on `compiler`,
including startup and shutdown.

## What the speedups measure

| Scope on GX10 | Comparison | Result |
| --- | --- | --- |
| [Warm source to 16 ELF objects](../hyp/evidence/E-21f16b63-fa56-419f-89b1-6688fb7cf38c.md) | 8,192 generated functions, fork `415cc6989` | 16.29× over materialized rustc, 1.11× over the same restricted compiler on CPU |
| [Clean Cargo release](../hyp/evidence/E-66008582-04d3-4479-b0c6-593d618735d8.md) | Five packages on `7fbfed3f1`, including one CPU-only graph | 0.655× cold, 1.078× with a persistent worker |
| [Earlier two-library policy](../hyp/evidence/E-f623f2c0-f209-4524-b260-ecf9d1c8a42e.md) | Five packages on `616db92ce`, four CPU-only graphs | 0.934× cold, 1.044× persistent |

**The 2× clean Cargo goal remains open.** The [broader policy](../candidates/source-confirmation/README.md)
uses the GPU in tiny, args-cli, generic and compiler. Rustc still performs host
analysis and MIR preparation for the indexed inputs. The same compiler passes
on CPU matched or beat GPU performance on these builds. With a persistent
worker the generated generic program took 17× as long to execute as the
pristine build. Neither full-suite policy passed the runtime quality gate.

The [original rustc profile](../hyp/evidence/E-c230042b-52bc-406a-a46c-af69d456257b.md)
estimated 1.15× across the suite if LLVM optimization and object emission
took zero time. In the generic graph those phases occupied 60 ms of a 1,454 ms
Cargo build. Rust type checks, borrow checks, MIR preparation and metadata
are the focus of the next native experiments.

The [Wasm experiment](../candidates/resident-cargo/README.md) ran the real
rustc driver through a GPU interpreter on selected crates. It was too slow
for the performance target. The [archived JIT](../cruft/native-rustc-jit/README.md)
only loaded part of the compiled image. Neither was used in the timings above.

Other candidates exercise [resolved HIR](../candidates/whole-hir/README.md), [typed MIR and unwinding](../candidates/typed-mir/README.md), [register allocation](../candidates/whole-regalloc/README.md), [mutable memory](../candidates/whole-memory/README.md), the [earlier optimizer](../candidates/resident-opt/README.md) and the [whole backend](../candidates/whole-backend/README.md).

## Start here

```sh
nix-shell
just setup
just e2e
just check
just build
```

Clone the parent without recursion. Inside the Nix shell, `just setup` fetches the shallow Rust base and restores our exact compiler revision from [rust.bundle](../candidates/resident-mir/rust.bundle). Upstream has only the base. Before editing a fresh checkout, create a local branch with `git -C candidates/resident-mir/rust switch -c gpu/resident-mir`. For each fork revision refresh the bundle with `git -C candidates/resident-mir/rust bundle create ../rust.bundle refs/heads/gpu/resident-mir ^520023de9bc5a90231e54237a7d453f9ed5f9a13` and stage the bundle and gitlink together.

`just e2e` compiles, links and runs a small native program with the shell compiler or an explicit `RUSTC`. It checks the environment only. Run `just test` locally for the timing and replay regression tests. The compiler fixture requires a Git clone of this parent repository. The rsynced GX10 directory lacks that Git history.

`just check` and `just build` invoke Rust bootstrap directly. Stage 1 artifacts stay under `candidates/resident-mir/rust/build/`. Keep that cache between edits. Allow space for the toolchain and downloads on the first build.

## GX10

The prepared workspace is `gx10:~/topics/rust_gpu_accel`. Run from the local Nix shell.

```sh
just sync
just pin-inputs
ssh gx10 'cd topics/rust_gpu_accel && nix-shell --run "just e2e"'
```

Sync is one-way. Both Rust checkouts must already have the same HEAD. It copies tracked working files, including unstaged edits. Stage new files first. It preserves remote Git state, caches and results. It does not remove obsolete files or transfer commits. Keep source edits local and check the remote diff against the intended source before profiling. Use a fresh checkout for a clean performance control.

## Performance control

After syncing and pinning, run the following in the GX10 workspace inside its Nix shell.

```sh
just prepare
just control
just preflight > runs/control/preflight.json
just candidate
```

`just control` bootstraps unmodified stage 1 in `runs/control/rust` with release optimizations, debug assertions off and incremental compilation disabled. The exact upstream pin and settings are in [control.py](../tools/control.py). Rebuilding reuses its separate Cargo cache. The development compiler retains its incremental configuration.

`just candidate` uses that same command in a separate clean checkout and records the verified compiler in `runs/candidate/build.json`. See [updating the performance checkout](../candidates/crate-batch/README.md#measurement) after a fork commit. The whole-library checks verify this record with `control.verified_candidate()` alongside the control. Batch experiments use `batch.manifest()`. Earlier measurements such as [the first GPU3 comparison](../hyp/evidence/E-17a21e3b-7bfb-44dc-97d7-0c5242ebba46.md) recorded the fork revision and compiler digest without enforcing the complete candidate sysroot and bootstrap record.

### Run the whole-crate checks

The profile checks require a clean [measureme](https://github.com/rust-lang/measureme) checkout at `runs/measureme`. In the GX10 Nix shell, prepare it once and fetch the extra registry package before running the gates.

```sh
git clone https://github.com/rust-lang/measureme.git runs/measureme
git -C runs/measureme checkout --detach d3d4cac8b18d53b55e6d5425371a4422c9d83c86
(cd runs/measureme && cargo build --release -p summarize -p crox)
cargo info adler2@2.0.1 --registry crates-io
just whole-source whole-hir whole-instances whole-lexer
just whole-cargo whole-batch
just whole-check whole-audit whole-regalloc typed-mir
just whole-backend resident-opt whole-memory
just whole-confirmation
```

Use the verified release compilers and a trusted local worker in a private workspace. GPU rlib builds require `-Cembed-bitcode=no`. The measured Cargo release profile already supplies it. Build a fresh target after changing a running service behind the same client. Cargo tracks direct worker changes and experimental selector flags.

Run [whole-confirmation](../candidates/whole-confirmation/README.md) without other test jobs. It samples cold and persistent service configurations, checks linked outputs and records independent CPU controls. The other recipes verify individual compiler modes and exercise negative cases, including [large-frame unwind and corrupted requests](../candidates/whole-backend/audit.py).

These recipes rebuild the worker. They require the matched release builds, CUDA, Nsight Systems and Compute Sanitizer. Each prints a fresh directory under `runs/`. The [seeded gate](../candidates/whole-backend/harden.py) checks linked native programs against LLVM and a Python reference, then replays malformed inputs, option conflicts and CUDA sanitizer checks. `just whole-backend` and `just resident-opt` also exercise a Cargo build with an explicit optimization override for the selected dependency. These are correctness checks outside the frozen timing protocol.

### Earlier experiments

After `just worker` and `just batch`, run `just linked` on GX10. Use `just linked --runtime-cpu 9` to pin native benchmark execution to one permitted CPU with `taskset`. Compilation and linking inherit the original CPU mask. The default keeps that mask for all processes. The manifest records both the inherited mask and the runtime selection. Report fixed-core results separately from unpinned runs.

`just pin-inputs` computes the intended fork, corpus and tool identities locally. Repeat after changing inputs. On GX10, preflight fails on a mismatched working tree, changed sysroot, dirty control or changed submodule. Initialized submodules must match their Git pins. The fork fingerprint covers working files outside Git metadata, bootstrap build output and Python caches. Preserve the preflight JSON with each experiment and reference its fingerprints from every observation. Call `control.preflight()` before timing from a script under `tools/` and set Cargo's `RUSTC` to the returned `rustc` path.

To check the profiler on a fresh output directory, compile `tools/smoke.rs` with `runs/control/rust/build/host/stage1/bin/rustc --edition=2021 -O -Zself-profile=DIR -o DIR/native`. Running `DIR/native 100` must print `5050`. Decode the profile with `summarize summarize --json DIR/*.mm_profdata` from [measureme](https://github.com/rust-lang/measureme/tree/d3d4cac8b18d53b55e6d5425371a4422c9d83c86) built using `cargo build --release -p summarize -p crox`.

## Historical Cargo experiments

The [five-package confirmation](../candidates/integrated/README.md) used fork `4b0cdece6`. Only one lexer function in one package reached the GPU. Its results describe that narrow experiment. The newer whole-library paths above have separate checks and evidence.

For the legacy regressions on GX10, use `just build` first to prepare the development compiler, then `just worker batch flat`, `just oracle --worker "$PWD/runs/worker"` and `just coverage cargo-gpu differential`.

The [native Cargo example](../candidates/resident-mir/README.md#native-cargo-dependencies) builds the frozen compiler workload with a GPU-generated Rust function in its lexer dependency. Run `just cargo-gpu` on GX10 to verify linker inputs, edited rebuilds and CPU coverage. Most Rust code in the suite still compiles on CPU.

After preparing both release compilers, run `just worker batch` and `just cargo-timing` in the GX10 Nix shell. The [harness](../tools/cargo_timing.py) rebuilds the flat worker, starts an immediate single-slot GPU service and measures clean release builds of the unchanged `compiler` package. Each build uses an empty target directory. The timer includes Cargo through native link. Archive inspection, console checks and the reference GPU capture happen outside the timer. Results live in `runs/cargo-timing-*/`.

The [two Cargo sweeps](../hyp/evidence/E-e086b7c8-3cf6-4466-accd-a081d1a98ecc.md) found no build speedup from moving just `rustc_lexer::is_whitespace` to the GPU. Repeat medians were 384 ms with pristine LLVM, 410 ms with fork LLVM, 422 ms with the single-thread flat CPU worker, 713 ms with a fresh GPU worker and 399 ms with a prestarted GPU service. The service took another 197 ms to start. Each mode had one warmup and ten balanced trials. The other three crates and six native members of the lexer stayed on CPU.

The [synthetic 4,096-export comparison](../hyp/evidence/E-7c14c11b-7b58-43c3-9ebf-a873b00f63e2.md) reached a paired 1.57× over LLVM through native link at O3. Flat CPU workers achieved similar times. The standalone path skips Cargo metadata work. Keep LLVM as the default until a broader set of real functions demonstrates a benefit.

## Research workflow

```sh
backlog task list --plain
backlog task view TASK-001 --plain
hyp status
hyp check
```

Use the Backlog CLI for actionable tasks and dependencies. Use Hyp for tentative explanations, falsification criteria, observations and raw evidence. Link records in both directions as work proceeds. Run these tools locally. The first experiment is the GX10 baseline in TASK-001 through TASK-003.
