# Run recipes inside nix-shell.
fork := "candidates/resident-mir/rust"

# List available commands.
default:
    @just --list

# Restore the exact Rust fork commit from upstream and the candidate bundle.
[group('compiler')]
setup:
    bash candidates/resident-mir/setup.sh

# Compile the CUDA worker with GX10's matching CUDA and system linker.
[group('compiler')]
worker:
    mkdir -p runs
    env PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -arch=sm_121 -O3 -std=c++17 -lineinfo candidates/resident-mir/worker.cu -o runs/worker
    python3 tools/control.py worker

# Build the persistent compiler and its matching client on GX10.
[group('compiler')]
batch:
    env PATH=/usr/local/cuda/bin:/usr/bin:/bin bash candidates/crate-batch/build.sh

# Measure persistent submission and batched GPU compilation on GX10.
[group('benchmarks')]
batch-test:
    python3 candidates/crate-batch/measure.py

# Build the CPU worker and CUDA event probe against the shared compiler.
[group('compiler')]
flat:
    mkdir -p runs
    g++ -std=c++17 -O3 -fopenmp -fno-strict-aliasing -Wall -Wextra candidates/flat-cpu/worker.cpp -o runs/flat-worker
    env PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -arch=sm_121 -O3 -std=c++17 -lineinfo -x cu candidates/flat-cpu/worker.cpp -o runs/flat-events

# Compare CPU thread counts, stock rustc and warm GPU compilation on GX10.
[group('benchmarks')]
flat-test: flat
    python3 candidates/flat-cpu/compare.py

# Sweep independent exports through native linking on GX10.
[group('benchmarks')]
[positional-arguments]
scale *args: worker flat batch
    python3 candidates/flat-cpu/scale.py "$@"

# Measure optimized pilot builds through linking and compare native program quality.
[group('benchmarks')]
[positional-arguments]
linked *args:
    python3 tools/linked.py "$@"

# Compare five clean Cargo release builds of the frozen lexer workload on GX10.
[group('benchmarks')]
cargo-timing: flat
    python3 tools/cargo_timing.py

# Replay historical single-function measurements at fork 4b0cdece6 only.
[group('benchmarks')]
[positional-arguments]
confirmation *phases: flat
    #!/usr/bin/env bash
    set -euo pipefail
    if [[ $# -eq 0 ]]; then set -- release warm profile developer; fi
    for phase in "$@"; do python3 tools/confirmation.py "$phase"; done

# Build the incremental stage 1 development compiler and its standard library.
[group('compiler')]
build:
    cd {{fork}} && python3 x.py build --config ../dev.toml --stage 1 compiler/rustc library

# Check the fork without producing a complete compiler.
[group('compiler')]
check:
    cd {{fork}} && python3 x.py check --config ../dev.toml compiler/rustc

# Compile, link and execute a native Rust fixture with the selected compiler.
[group('test')]
e2e:
    python3 tools/smoke.py

# Test measurement checks in an isolated local checkout.
[group('test')]
test:
    python3 -m unittest discover -s tools

# Compare native pilot objects on GX10. Add --worker PATH to require the GPU path.
[group('test')]
[positional-arguments]
oracle *args:
    python3 tools/oracle.py "$@"

# Check device stress cases, upstream tests, edited Cargo builds and coverage on GX10.
[group('test')]
coverage:
    python3 tools/gpu_coverage.py

# Check generated Rust at O0 and O3 against a Python oracle on GX10.
[group('test')]
[positional-arguments]
differential *args: flat
    python3 tools/differential.py "$@"

# Prove Cargo rlib metadata, GPU object identity and dependency invalidation on GX10.
[group('test')]
cargo-gpu:
    python3 tools/gpu_cargo.py

# Exercise multiple selected predicates in real registry dependencies on GX10.
[group('test')]
real-rust: flat
    python3 tools/real_rust.py

# Profile bounded frontend checks and parallel MIR packing on GX10.
[group('benchmarks')]
parallel-prep:
    python3 candidates/parallel-prep/prep.py

# Measure warp and block scheduling within one crate on GX10.
[group('benchmarks')]
unit-parallel:
    python3 candidates/unit-parallel/measure_units.py

# Compare parallel IR analysis against the serial allocator on GX10.
[group('benchmarks')]
ir-parallel:
    python3 candidates/ir-parallel/measure_ir.py

# Compare persistent stream schedules and trace actual concurrent kernels on GX10.
[group('benchmarks')]
unit-streams:
    python3 candidates/unit-streams/measure_streams.py

# Replay immediate dominators on the full GX10 MIR inventory and per compiler unit.
[group('benchmarks')]
mir-graphs:
    mkdir -p runs
    env PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -arch=sm_121 -O3 -std=c++17 -lineinfo -Xptxas=-v candidates/mir-graphs/dom.cu -o runs/dom
    python3 candidates/mir-graphs/replay_cfg.py

# Fetch pinned workload dependencies before entering offline measurement mode.
[group('benchmarks')]
prepare:
    python3 tools/corpus.py prepare
    cargo fetch --locked --manifest-path candidates/real-rust/Cargo.toml

# Validate clean, no-op and edited builds of the frozen corpus offline.
[group('benchmarks')]
corpus:
    python3 tools/corpus.py verify

# Copy research files and fork sources into the prepared GX10 workspace.
[group('remote')]
sync:
    bash tools/sync.sh

# Send local source fingerprints to GX10 independently of the working copy.
[group('remote')]
pin-inputs:
    python3 tools/control.py pin

# Build the isolated stage 1 control on GX10.
[group('benchmarks')]
control:
    python3 tools/control.py build

# Build and fingerprint the matched release fork on GX10.
[group('benchmarks')]
candidate:
    python3 tools/control.py candidate

# Verify GX10 inputs and emit the control identity before a measurement run.
[group('benchmarks')]
preflight:
    python3 tools/control.py preflight

# Measure the frozen CPU matrix in a new GX10 directory.
[group('benchmarks')]
baseline directory:
    python3 tools/baseline.py {{quote(directory)}}

# Collect Cargo, rustc and LLVM release traces independently of latency samples.
[group('benchmarks')]
trace directory:
    python3 tools/trace.py {{quote(directory)}}

# Profile the frozen release suite and capture post-cleanup MIR graphs on GX10.
[group('benchmarks')]
[positional-arguments]
inventory directory *args:
    python3 tools/inventory.py "$@"

# Reduce the latency matrix and model zero-cost stages in separate traces.
[group('benchmarks')]
report samples traces:
    @python3 tools/report.py {{quote(samples)}} {{quote(traces)}}

# Bootstrap balanced paired Cargo samples and compare the cold and warm suites.
[group('benchmarks')]
[positional-arguments]
confirmation-report release warm profile developer:
    @python3 tools/confirmation_report.py "$@"

# Build the one-submission AArch64 backend for complete rlibs on GX10.
[group('compiler')]
whole-worker:
    bash candidates/whole-backend/build.sh

# Verify native Cargo use, full Unicode parity and a large generated crate on GX10.
[group('benchmarks')]
whole-backend: whole-worker
    python3 candidates/whole-backend/check.py

# Check the earlier MIR optimizer through native code execution on GX10.
[group('benchmarks')]
resident-opt: whole-worker
    python3 candidates/resident-opt/measure.py

# Verify typed mutable memory, native Rust calls and panic paths on GX10.
[group('benchmarks')]
whole-memory: whole-worker
    python3 candidates/whole-memory/check_memory.py

# Stress the GPU1–3 whole-rlib modes against LLVM, malformed inputs and CUDA sanitizers on GX10.
[group('test')]
whole-check: whole-worker
    python3 candidates/whole-backend/harden.py

# Stress a large unwinding frame and reject corrupted typed requests on GX10.
[group('test')]
whole-audit: whole-worker
    python3 candidates/whole-backend/audit.py

# Compare register allocation and stack-only execution for whole libraries on GX10.
[group('benchmarks')]
whole-regalloc: whole-worker
    python3 candidates/whole-regalloc/measure.py

# Check early typed MIR, unwind and native runtime against release LLVM on GX10.
[group('benchmarks')]
typed-mir: whole-worker
    python3 candidates/typed-mir/check_typed.py

# Check HIR diagnostics, native clients, sanitizer results and GX10 traces.
[group('benchmarks')]
whole-hir: whole-worker
    python3 candidates/whole-hir/check_hir.py

# Specialize generic MIR templates for unicode-xid and verify native consumers on GX10.
[group('benchmarks')]
whole-instances: whole-worker
    python3 candidates/whole-instances/check_instances.py

# Compile the complete frozen lexer and check native behavior and unwind on GX10.
[group('benchmarks')]
whole-lexer: whole-worker
    python3 candidates/whole-lexer/check_lexer.py

# Compile raw Rust source to AArch64 objects before rustc session creation on GX10.
[group('benchmarks')]
whole-source: whole-worker
    python3 candidates/whole-source/check_source.py

# Verify both complete native dependencies and trace a frozen Cargo build on GX10.
[group('test')]
whole-cargo: whole-worker
    python3 candidates/whole-cargo/check_cargo.py

# Measure concurrent whole-crate Rust compilation, including direct source and Cargo.
[group('benchmarks')]
whole-batch: whole-worker
    python3 candidates/whole-batch/measure_batch.py

# Confirm clean cold and persistent whole-compiler builds on the frozen GX10 suite.
[group('benchmarks')]
whole-confirmation: whole-worker
    python3 candidates/whole-confirmation/confirm.py

# Map frozen Cargo critical paths and measure native quality and CPU controls on GX10.
[group('benchmarks')]
coverage-model: whole-worker
    python3 candidates/coverage-model/measure_coverage.py

# Compile raw Rust libraries on GX10 and verify imports with the pinned stock compiler.
[group('benchmarks')]
source-rlib: whole-worker
    python3 candidates/source-rlib/check_library.py

# Compare source specialization, enum and record layouts and native calls against rustc.
[group('benchmarks')]
source-types: whole-worker
    python3 candidates/source-types/check_types.py

# Compile locked Unicode tables, char trait and generic search from a single source upload.
[group('benchmarks')]
source-unicode: whole-worker source-flat-worker
    python3 candidates/source-unicode/check_unicode.py

# Verify raw-source Cargo builds, dirty-unit identity and resident concurrency on GX10.
[group('benchmarks')]
source-cargo: whole-worker
    python3 candidates/source-cargo/measure_source.py

# Compare device optimizer groups and generated-program quality on GX10.
[group('benchmarks')]
device-ssa: whole-worker
    python3 candidates/device-ssa/measure_ssa.py

# Build the independent host schedule for source, typed and wide MIR inputs.
[group('compiler')]
source-flat-worker:
    bash candidates/source-flat-cpu/build.sh

# Measure clean Cargo on GX10 with identical CPU and GPU compiler algorithms.
[group('benchmarks')]
source-flat-cpu: whole-worker source-flat-worker
    python3 candidates/source-flat-cpu/compare_flat.py

# Verify executable ownership, unwind and metadata, then profile release Cargo on GX10.
[group('benchmarks')]
source-programs: whole-worker source-flat-worker
    python3 candidates/source-programs/check_programs.py

# Verify resident option parsing, native definitions and panic cleanup on GX10.
[group('benchmarks')]
source-args: whole-worker source-flat-worker
    python3 candidates/source-args/check_args.py

# Audit both complete GPU7 units of the frozen generic graph and profile GX10 Cargo.
[group('benchmarks')]
source-itertools: whole-worker source-flat-worker
    python3 candidates/source-itertools/check_itertools.py

# Verify the full frozen native Cargo suite, CPU controls and critical paths on GX10.
[group('benchmarks')]
[positional-arguments]
source-confirmation *phases:
    #!/usr/bin/env bash
    set -euo pipefail
    if [[ $# -eq 0 ]]; then set -- profiles developer release; fi
    for phase in "$@"; do python3 candidates/source-confirmation/suite.py "$phase"; done

# Build the pinned Rust compiler and embed it in CUDA and CPU launchers on GX10.
[group('compiler')]
resident-rustc:
    bash candidates/resident-rustc/build.sh

# Check raw crate graphs, diagnostics and the resident native path on GX10.
[group('test')]
resident-rustc-check: resident-rustc
    python3 candidates/resident-rustc/check.py

# Verify ordinary Cargo graphs and native linking through the resident driver on GX10.
[group('test')]
[positional-arguments]
resident-cargo *suite: resident-rustc
    python3 candidates/resident-cargo/check.py "$@"

# Measure concurrent Wasm interpreters and independent rustc metadata jobs on GX10.
[group('benchmarks')]
resident-concurrency: resident-rustc
    bash candidates/resident-concurrency/build.sh
    PYTHONPATH=runs/resident-rustc/engine /usr/bin/python3 candidates/resident-concurrency/check.py

# Build the matched GPU7 layout and scheduling candidates on GX10.
[group('compiler')]
performance-worker:
    bash candidates/performance-screen/build.sh

# Screen native backend layouts and schedules alongside clean Cargo controls.
[group('benchmarks')]
performance-screen: whole-worker source-flat-worker performance-worker
    python3 candidates/performance-screen/run.py

# Measure rustc query dependencies and the available time for a GPU replacement.
[group('benchmarks')]
query-schedule:
    python3 candidates/query-schedule/run.py

# Replay measured rustc body dependencies using three GPU memory layouts.
[group('benchmarks')]
[positional-arguments]
analysis-layout *source:
    bash candidates/analysis-layout/build.sh
    python3 candidates/analysis-layout/run.py "$@"

# Compare clean release builds with device-resident Rust constant evaluation.
[group('benchmarks')]
source-queries: whole-worker source-flat-worker
    python3 candidates/source-queries/screen.py

# Export pre-analysis rustc HIR, compare with stock and validate the GPU upload on GX10.
[group('benchmarks')]
query-input:
    python3 candidates/query-input/run.py

# Compare native analysis, loan checks and object emission on the resolved HIR fixtures.
[group('benchmarks')]
resident-analysis:
    python3 candidates/resident-analysis/run.py

# Measure the typed HIR handoff before local MIR construction on GX10.
[group('benchmarks')]
typed-analysis:
    python3 candidates/typed-analysis/run.py

# Test both native analysis entry points on a Cargo consumer and public API edit.
[group('benchmarks')]
analysis-journey:
    python3 candidates/analysis-journey/run.py

# Compare GPU7 register placement and frame access on the frozen generic package.
[group('benchmarks')]
native-quality: whole-worker source-flat-worker
    bash candidates/native-quality/build.sh
    python3 candidates/native-quality/run.py

# Compare native GPU7 scheduling policies on live Cargo submissions.
[group('benchmarks')]
stage-service: whole-worker source-flat-worker
    bash candidates/stage-service/build.sh
    python3 candidates/stage-service/run.py

# Measure cold startup, deferred initialization and reuse through executable completion.
[group('benchmarks')]
early-context: worker batch flat whole-worker source-flat-worker
    python3 -B candidates/early-context/run.py

# Compare serial and parallel ELF construction within resident HIR compilation on GX10.
[group('benchmarks')]
parallel-object:
    python3 -Bu candidates/parallel-object/run.py

# Compare resolved declarations and operands against pristine HIR before host inference.
[group('benchmarks')]
resolved-declarations:
    python3 -Bu candidates/resolved-declarations/run.py

# Measure canonical declaration paths against rustc's visible names on the pinned lexer.
[group('benchmarks')]
canonical-paths:
    python3 -Bu candidates/canonical-paths/run.py

# Build resolved Rust libraries on GX10 and exercise a pristine metadata consumer.
[group('benchmarks')]
analysis-rlib:
    python3 -Bu candidates/analysis-rlib/run.py

# Test dirty Cargo submissions, library replacement and pristine client execution on GX10.
[group('benchmarks')]
analysis-client:
    python3 -Bu candidates/analysis-client/run.py

# Compare native UTF-8 cursor compilation with stock Rust on GX10.
[group('benchmarks')]
borrowed-aggregates:
    python3 -Bu candidates/borrowed-aggregates/run.py

# Check repeated imports at the parallel ELF planner's capacity and reject overflow on GX10.
[group('benchmarks')]
parallel-capacity:
    python3 -Bu candidates/parallel-object/capacity.py

# Import whole GPU6 and GPU7 libraries from pristine Rust on GX10.
[group('benchmarks')]
stock-whole: whole-worker
    python3 -Bu candidates/stock-whole/run.py

# Compare single-session typed syntax with paired projections and stock HIR and THIR.
[group('benchmarks')]
typed-declarations:
    python3 -Bu candidates/typed-declarations/run.py

# Measure native GPU6 and GPU7 in a frozen Cargo graph with pristine downstream rustc.
[group('benchmarks')]
stock-graph: whole-worker source-flat-worker
    python3 -Bu candidates/stock-graph/run.py

# Compare resident typed lowering across all lexer bodies with stock MIR.
[group('benchmarks')]
lexer-mir:
    python3 -Bu candidates/lexer-mir/run.py

# Execute the CUDA-compiled unescape_char call graph against stock Rust on GX10.
[group('benchmarks')]
lexer-native:
    python3 -Bu candidates/lexer-native/run.py

# Compare native typed compiler schedules on identical GX10 images.
[group('benchmarks')]
lexer-parallel:
    python3 -Bu candidates/lexer-parallel/run.py

# Compare device-compiled first_token and stock Rust with full variant payloads.
[group('benchmarks')]
lexer-token:
    python3 -Bu candidates/lexer-token/run.py

# Profile typed image preparation and verify the resulting CUDA objects.
[group('benchmarks')]
lexer-packing:
    python3 -Bu candidates/lexer-packing/run.py

# Screen a locked Cargo first_token client with private native delivery.
[group('benchmarks')]
lexer-delivery:
    python3 -Bu candidates/lexer-delivery/run.py

# Infer a real escape graph from resolved declarations before CPU typeck.
[group('benchmarks')]
lexer-infer:
    python3 -Bu candidates/lexer-infer/run.py

# Challenge typed lexer publication with invalid lifetimes and archive swaps.
[group('benchmarks')]
lexer-audit:
    python3 -Bu candidates/lexer-delivery/audit.py

# Compile and interleave two typed lexer iterators on GX10.
[group('benchmarks')]
lexer-iterator:
    python3 -Bu candidates/lexer-iterator/run.py

# Build the frozen compiler package using the native iterator backend.
[group('benchmarks')]
iterator-cargo:
    python3 -Bu candidates/iterator-cargo/run.py

# Measure Cargo builds reusing rustc driver sessions and a native iterator service.
[group('benchmarks')]
iterator-driver:
    python3 -Bu candidates/iterator-driver/run.py

# Compare device register placement against the previous iterator and stock Cargo.
[group('benchmarks')]
iterator-quality:
    python3 -Bu candidates/iterator-quality/run.py

# Infer a real move closure and its token graph from resolved declarations on CUDA.
[group('benchmarks')]
iterator-infer:
    python3 -Bu candidates/iterator-infer/run.py

# Compare serial, streamed and stage-grouped native iterator compilation.
[group('benchmarks')]
iterator-batch:
    python3 -Bu candidates/iterator-batch/run.py

# Measure native inference and optimized iterator generation through Cargo.
[group('benchmarks')]
iterator-fused:
    python3 -Bu candidates/iterator-fused/run.py

# Challenge native optimizer guards, service recovery and batch isolation under CUDA tools.
[group('benchmarks')]
iterator-audit:
    python3 -Bu candidates/iterator-audit/run.py

# Import native iterator metadata and execute Rust ABI entries with the stock compiler.
[group('benchmarks')]
lexer-publication:
    python3 -Bu candidates/lexer-publication/run.py

# Compile generated lexer traits alongside the native iterator in a typed submission.
[group('benchmarks')]
lexer-derives:
    python3 -Bu candidates/lexer-derives/run.py

# Compile the lexer's escape routines, closures and shebang handling together.
[group('benchmarks')]
lexer-callbacks:
    python3 -Bu candidates/lexer-callbacks/run.py

# Compile the typed lexer in one native submission and unwind across callbacks.
[group('benchmarks')]
lexer-module:
    python3 -Bu candidates/lexer-module/run.py

# Infer all lexer roots from resolved declarations before native code generation.
[group('benchmarks')]
lexer-resolved:
    python3 -Bu candidates/lexer-resolved/run.py

# Import both whole-lexer GPU libraries from stock rustc and measure the Cargo graph.
[group('benchmarks')]
lexer-library:
    python3 -Bu candidates/lexer-library/run.py

# Measure iterator register forwarding inside the complete published lexer.
[group('benchmarks')]
lexer-quality:
    python3 -Bu candidates/lexer-quality/run.py

# Challenge a completed whole-lexer run and replay its exact inputs under Compute Sanitizer.
[group('benchmarks')]
[positional-arguments]
lexer-library-audit run:
    python3 -Bu candidates/lexer-audit/run.py "$1"

# Measure native Cargo dispatch and resident rustc sessions with whole-library publication.
[group('benchmarks')]
lexer-service:
    python3 -Bu candidates/lexer-service/run.py

# Compare stock control flow, specialization and AArch64 call graphs in recorded runs.
[group('benchmarks')]
[positional-arguments]
lexer-parity *args:
    python3 -B candidates/lexer-parity/run.py "$@"

# Measure independent whole-library requests with matched serial, streamed and grouped schedules.
[group('benchmarks')]
lexer-wide:
    python3 -Bu candidates/lexer-wide/run.py

# Compare GPU loan flow with stock borrowck at each diagnostic MIR point.
[group('benchmarks')]
lexer-loans:
    python3 -Bu candidates/lexer-loans/run.py

# Generate loan facts on device and verify published libraries against stock rustc.
[group('benchmarks')]
lexer-loans-native:
    python3 -Bu candidates/lexer-loans/native.py

# Capture native origin and loan masks and pristine MIR for location comparison.
[group('benchmarks')]
lexer-loans-alignment:
    python3 -Bu candidates/lexer-loans/alignment.py

# Emit native generic IR and compare stock and erased specialization graphs.
[group('benchmarks')]
lexer-instances:
    python3 -Bu candidates/lexer-instances/run.py

# Restore the fork and compare fresh and persistent library services in a clean GX10 clone.
[group('benchmarks')]
lexer-replay:
    bash candidates/lexer-replay/restore.sh

# Check loan masks, export packets, mixed batches and clean Cargo receipts on GX10.
[group('benchmarks')]
[positional-arguments]
lexer-native-audit loans instances wide replay:
    python3 -Bu candidates/lexer-audit/native.py "$1" "$2" "$3" "$4"

# Check the local research archive, dependency graph and links using a fresh Hyp JSON export.
[group('benchmarks')]
[positional-arguments]
research-audit export:
    python3 -B tools/research_audit.py "$1"

# Link the native HIR library and GPU7 executable compilers into one worker.
[group('compiler')]
program-worker:
    bash candidates/compiler-program/build.sh

# Measure the locked compiler workspace with both native code generators.
[group('benchmarks')]
compiler-program: whole-worker program-worker
    python3 -Bu candidates/compiler-program/run.py

# Build the native consumer backend and original Rust lexer compiler into one worker.
[group('compiler')]
original-program-worker:
    bash candidates/original-program/build.sh

# Measure the original lexer and its real consumer in the same GPU context.
[group('benchmarks')]
[positional-arguments]
original-program *args: whole-worker original-program-worker
    python3 -Bu candidates/original-program/run.py "$@"

# Replay the original lexer and native consumer through fresh builds and edits on GX10.
[group('benchmarks')]
original-journey:
    bash candidates/lexer-replay/restore.sh original-journey

# Relink real native objects with static and shared Rust runtimes on GX10.
[group('benchmarks')]
[positional-arguments]
program-runtime replay:
    python3 -Bu candidates/program-runtime/run.py "$1"

# Build the matched CPU and CUDA AArch64 linkers on GX10.
[group('benchmarks')]
program-link-worker:
    bash candidates/program-link/build.sh

# Replay the compiler package through both native linkers and GNU ld.
[group('benchmarks')]
[positional-arguments]
program-link replay: program-link-worker
    python3 -Bu candidates/program-link/run.py "$1"

# Compile the original two dependency libraries on one two-slot worker.
[group('benchmarks')]
[positional-arguments]
graph-libraries *args: whole-worker source-flat-worker
    python3 -Bu candidates/graph-libraries/run.py "$@"

# Build workers that retain per-build objects through the final link.
[group('compiler')]
graph-resident-worker:
    bash candidates/compiler-program/build.sh --graph

# Compare resident objects and archive uploads for the four-unit Cargo graph.
[group('benchmarks')]
[positional-arguments]
graph-resident *args: whole-worker graph-resident-worker
    python3 -Bu candidates/graph-resident/run.py "$@"

# Profile isolated Cargo builds with serial, concurrent and grouped GPU modules.
[group('benchmarks')]
[positional-arguments]
graph-parallel *args: whole-worker graph-resident-worker
    python3 -Bu candidates/graph-parallel/run.py "$@"

# Compile the resident GPU worker with CUDA per-thread default streams.
[group('compiler')]
graph-streams-worker:
    bash candidates/compiler-program/build.sh --graph-streams

# Build the persistent multi-library CUDA compiler and its pinned client.
[group('compiler')]
lexer-cohort-worker:
    bash candidates/lexer-cohort/build.sh

# Profile independent CUDA streams and grouped grids on real GX10 Cargo builds.
[group('benchmarks')]
[positional-arguments]
lexer-cohort *args: whole-worker graph-resident-worker lexer-cohort-worker
    bash candidates/program-discovery/build.sh
    python3 -Bu candidates/lexer-cohort/run.py "$@"

# Build the warp-parallel lexer and its matching IPC client.
[group('compiler')]
lexer-dataflow-worker:
    bash candidates/lexer-dataflow/build.sh

# Measure per-owner inference and MIR construction against serial CUDA and CPU.
[group('benchmarks')]
[positional-arguments]
lexer-dataflow *args: whole-worker graph-resident-worker lexer-cohort-worker lexer-dataflow-worker
    bash candidates/program-discovery/build.sh
    python3 -Bu candidates/lexer-dataflow/run.py "$@"

# Compare shared and independent lexer streams on eight fresh Cargo targets.
[group('benchmarks')]
graph-streams: whole-worker graph-resident-worker graph-streams-worker
    python3 -Bu candidates/graph-parallel/run.py --width 8 --streams --no-grouped

# Replay the four-crate graph, discovery, dependency edits and GPU timelines in a clean clone.
[group('benchmarks')]
graph-journey:
    bash candidates/lexer-replay/restore.sh graph-journey

# Replay the admitted native compiler variants on one and eight fresh GX10 targets.
[group('benchmarks')]
[positional-arguments]
graph-replay *args:
    bash candidates/lexer-replay/restore.sh graph-replay "$@"

# Replay the admitted CUDA and CPU pipelines from a clean checkout on GX10.
[group('benchmarks')]
graph-bulk:
    python3 -B candidates/graph-bulk/admission.py
    bash candidates/lexer-replay/restore.sh graph-bulk

# Verify the captured GX10 Cargo clocks and CUDA launch overlap offline.
[group('benchmarks')]
graph-bulk-audit:
    python3 -B candidates/graph-bulk/verify.py

# Run the pinned indexed control in its own b9b4747 checkout and release cache.
[group('benchmarks')]
[positional-arguments]
graph-bulk-indexed checkout cache:
    script="$PWD/candidates/graph-bulk/indexed.py"; export LEXER_CACHE="$(realpath -e "$2")"; cd "$1" && python3 -Bu "$script"

# Profile stock rustc across the suite and check the prepared graph-bulk checkout on GX10.
[group('benchmarks')]
[positional-arguments]
graph-activity checkout:
    #!/usr/bin/env bash
    set -euo pipefail
    logs=$(mktemp -d "$PWD/runs/activity-XXXXXXXX")
    python3 -Bu candidates/graph-activity/stock.py | tee "$logs/stock.log"
    driver="$PWD/candidates/graph-activity/run.py"
    export LEXER_CACHE="$PWD/runs"
    (cd "$1" && python3 -Bu "$driver") | tee "$logs/native.log"
    stock=$(tail -1 "$logs/stock.log")
    native=$(dirname "$(tail -1 "$logs/native.log")")
    python3 -B candidates/graph-activity/evidence.py "$stock" "$native" | tee "$logs/verified.json"

# Compare four-unit clean Cargo schedules and trace distinct edits on GX10.
[group('benchmarks')]
[positional-arguments]
graph-activity-probe checkout:
    #!/usr/bin/env bash
    set -euo pipefail
    logs=$(mktemp -d "$PWD/runs/activity-probe-XXXXXXXX")
    driver="$PWD/candidates/graph-activity"
    export LEXER_CACHE="$PWD/runs"
    cd "$1"
    python3 -Bu "$driver/cost_screen.py" | tee "$logs/screen.log"
    python3 -Bu "$driver/build_probe.py" | tee "$logs/build.log"
    python3 -Bu "$driver/probe.py" "$(tail -1 "$logs/build.log")" | tee "$logs/probe.log"
    screen=$(dirname "$(tail -1 "$logs/screen.log")")
    probe=$(dirname "$(tail -1 "$logs/probe.log")")
    python3 -B "$driver/replay_activity.py" "$screen" "$probe" | tee "$logs/verified.json"

# Recompute dependency cuts, verify binary provenance and reject crossed witnesses offline.
[group('benchmarks')]
[positional-arguments]
graph-activity-replay screen probe:
    python3 -B candidates/graph-activity/test_schedule.py "$1/results.json"
    python3 -B candidates/graph-activity/test_lanes.py "$2"
    python3 -B candidates/graph-activity/replay_activity.py "$1" "$2"

# Compare guarded single-context and split lexer builds from a clean GX10 checkout.
[group('benchmarks')]
[positional-arguments]
lexer-session *args:
    bash candidates/lexer-replay/restore.sh lexer-session "$@"

# Replay the indexed release control from an isolated b9b4747 checkout and cache.
[group('benchmarks')]
[positional-arguments]
lexer-session-control checkout cache:
    script="$PWD/candidates/lexer-session/indexed.py"; export LEXER_CACHE="$(realpath -e "$2")"; cd "$1" && python3 -Bu "$script"

# Compare indexed Unicode tables against the serial GPU and CPU schedules on GX10.
[group('benchmarks')]
[positional-arguments]
graph-tables *args: whole-worker graph-resident-worker
    python3 -Bu candidates/graph-tables/run.py "$@"

# Compare forked rustc_driver sessions with per-crate dispatch on fresh Cargo targets.
[group('benchmarks')]
[positional-arguments]
graph-native *args: whole-worker graph-resident-worker
    bash candidates/program-discovery/build.sh
    python3 -Bu candidates/graph-native/run.py "$@"

# Build the source-only expression, type, MIR and object workers on GX10.
[group('compiler')]
lexer-front-worker:
    mkdir -p runs/lexer-front
    g++ -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-front/worker.cu -o runs/lexer-front/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-front/worker.cu -o runs/lexer-front/gpu

# Compare native source compilation with a separate stock compiler oracle.
[group('benchmarks')]
lexer-front: lexer-front-worker
    python3 -Bu candidates/lexer-front/experiment.py

# Build raw Rust data type expansion and native object workers on GX10.
[group('compiler')]
lexer-source-graph-worker:
    mkdir -p runs/lexer-source-graph
    g++ -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-source-graph/worker.cu -o runs/lexer-source-graph/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-source-graph/worker.cu -o runs/lexer-source-graph/gpu

# Compare source-derived Rust definitions on CPU and CUDA with pinned stock.
[group('benchmarks')]
lexer-source-graph: lexer-source-graph-worker
    python3 -Bu candidates/lexer-source-graph/experiment.py

# Profile raw lexer source through owner and binding discovery on GX10.
[group('benchmarks')]
lexer-source:
    mkdir -p runs/lexer-source
    g++ -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-source/worker.cu -o runs/lexer-source/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-source/worker.cu -o runs/lexer-source/gpu
    python3 -Bu candidates/lexer-source/run.py

# Build the GPU7 inliner and optimized private iterator on GX10.
[group('compiler')]
graph-codegen-worker:
    bash candidates/graph-codegen/build.sh

# Measure compiler-package code generation and executable quality on GX10.
[group('benchmarks')]
graph-codegen: whole-worker graph-resident-worker graph-codegen-worker
    python3 -Bu candidates/graph-codegen/run.py

# Build the GPU7 and PIE1 compiler workers for GX10.
[group('compiler')]
program-linked-worker:
    bash candidates/compiler-program/build.sh --linked

# Measure fused compilation and linking with fresh Cargo targets in a clean clone.
[group('benchmarks')]
program-linked:
    bash candidates/lexer-replay/restore.sh program-linked

# Measure Cargo discovery through the native compiler and PIE link in a clean clone.
[group('benchmarks')]
program-discovery:
    bash candidates/lexer-replay/restore.sh program-discovery

# Run the Cargo discovery experiment in the prepared GX10 workspace.
[group('benchmarks')]
[positional-arguments]
program-discovery-dev *args: whole-worker program-linked-worker program-link-worker
    bash candidates/program-discovery/build.sh
    python3 -Bu candidates/program-discovery/run.py --development "$@"

# Build baseline and revised GPU7 register allocation, transfers and branches.
[group('compiler')]
program-hot-worker:
    bash candidates/program-hot/build.sh

# Profile the emitted code against both lexer archives from a clean Cargo replay.
[group('benchmarks')]
[positional-arguments]
program-hot replay: program-hot-worker
    python3 -Bu candidates/program-hot/run.py "$1"

# Restore a clean GX10 checkout and check native Cargo builds and edits.
[group('benchmarks')]
compiler-replay:
    bash candidates/lexer-replay/restore.sh compiler

# Compare native places, loan identities and reachable events with pristine MIR.
[group('benchmarks')]
lexer-places:
    python3 -Bu candidates/lexer-places/run.py

# Check captured program and place inputs under the CUDA sanitizers on GX10.
[group('benchmarks')]
[positional-arguments]
compiler-device-audit programs places replay:
    python3 -Bu candidates/compiler-audit/device.py "$1" "$2" "$3"

# Reconcile captured executable, place and Cargo evidence without a GPU.
[group('benchmarks')]
[positional-arguments]
compiler-audit programs places replay:
    python3 -B candidates/compiler-audit/proof.py "$1"
    python3 -B candidates/compiler-audit/points.py "$2"
    python3 -B candidates/compiler-audit/replay.py "$3"

# Compile eight independent executable variants on GX10 with pinned dependencies.
[group('benchmarks')]
[positional-arguments]
compiler-parallel programs:
    python3 -Bu candidates/compiler-parallel/run.py "$1"

# Build eight Cargo targets against one shared lexer in a single CUDA context.
[group('benchmarks')]
compiler-workspace: whole-worker program-worker
    python3 -Bu candidates/compiler-workspace/run.py

# Reconcile the 10x end-to-end budget with the measured GX10 Cargo schedules.
[group('benchmarks')]
compiler-budget:
    python3 -B candidates/compiler-budget/run.py

# Construct and check original lexer runtime MIR with both GPU boundaries.
[group('benchmarks')]
lexer-runtime-mir:
    python3 -Bu candidates/lexer-runtime-mir/run.py

# Build the raw Rust source to final executable client.
[group('compiler')]
source-driver:
    bash candidates/source-executable/build.sh

# Measure direct native compilation through final executable publication on GX10.
[group('benchmarks')]
source-executable: whole-worker source-flat-worker source-driver
    python3 -Bu candidates/source-executable/run.py

# Build the opt-in Cargo driver for dependency-free native executables.
[group('compiler')]
executable-driver:
    bash candidates/executable-cargo/build.sh

# Measure eight concurrent source-to-executable builds under real Cargo.
[group('benchmarks')]
executable-cargo: whole-worker source-flat-worker executable-driver
    python3 -Bu candidates/executable-cargo/run.py

# Compare distributed source indexing and HIR offsets with the original CUDA schedule.
[group('benchmarks')]
source-scan: whole-worker source-flat-worker source-driver executable-driver
    python3 -Bu candidates/source-scan/run.py

# Isolate Cargo target discovery overhead with matched CPU and GPU workers.
[group('benchmarks')]
target-discovery: whole-worker source-flat-worker executable-driver
    python3 -Bu candidates/target-discovery/run.py

# Charge CUDA startup once while Cargo discovers and builds eight independent executables.
[group('benchmarks')]
cold-executable: whole-worker source-flat-worker executable-driver
    python3 -Bu candidates/cold-executable/run.py

# Scale eight Cargo jobs over 8, 32 and 64 independent generated Rust binaries.
[group('benchmarks')]
[positional-arguments]
source-throughput *args: whole-worker source-flat-worker executable-driver
    python3 -Bu candidates/source-throughput/run.py "$@"

# Validate device-defined runtime MIR inside the pinned compiler session on GX10.
[group('benchmarks')]
lexer-intern:
    python3 -Bu candidates/lexer-intern/run.py

# Publish GPU lexer bodies and exercise their original generic callbacks with stock Rust.
[group('benchmarks')]
lexer-exports:
    python3 -Bu candidates/lexer-exports/run.py

# Test resident MIR unwind simplification and compare downstream mono items on GX10.
[group('benchmarks')]
lexer-inline:
    python3 -Bu candidates/lexer-inline/run.py

# Compare GPU parameter usage with the pinned metadata encoder and stock imports.
[group('benchmarks')]
[positional-arguments]
lexer-attributes *args:
    python3 -Bu candidates/lexer-attributes/run.py "$@"

# Compare core method specialization, stock imports and native client cost on GX10.
[group('benchmarks')]
[positional-arguments]
lexer-specialization *args:
    python3 -Bu candidates/lexer-specialization/run.py "$@"

# Compare metadata inferred from final device instructions with stock imports.
[group('benchmarks')]
lexer-publish:
    timeout 900s python3 -Bu candidates/lexer-publish/run.py

# Compare parallel and serial MIR publication with fresh stock clients on GX10.
[group('benchmarks')]
lexer-warp-publish:
    timeout 1200s python3 -Bu candidates/lexer-warp-publish/run.py

# Charge projection, worker, host encoding and archive output in a single rustc session.
[group('benchmarks')]
lexer-fused-publish:
    timeout 600s python3 -Bu candidates/lexer-fused-publish/run.py

# Replay the pinned GX10 publication workers, rotating source order under load.
[group('benchmarks')]
lexer-interleaved:
    timeout 240s python3 -Bu candidates/lexer-warp-publish/interleave.py

# Read the frozen fused archives and compare full stock specialization keys on GX10.
[group('benchmarks')]
lexer-fused-imports:
    timeout 240s python3 -Bu candidates/lexer-fused-publish/imports.py

# Test atomic publication and recovery for a completed lexer-publish run.
[group('benchmarks')]
[positional-arguments]
lexer-publish-recovery run:
    timeout 180s python3 -Bu candidates/lexer-publish/transaction.py "$1"

# Trace concrete call paths and stock instance keys from a completed lexer-exports run.
[group('benchmarks')]
[positional-arguments]
lexer-original-instances run:
    python3 -Bu candidates/lexer-instances/original.py "$1"

# Build the frozen compiler package using original GPU lexer metadata in a clean GX10 clone.
[group('benchmarks')]
lexer-original-cargo:
    bash candidates/lexer-replay/restore.sh original

# Check Cargo freshness when the native lexer changes its MIR unwind policy.
[group('benchmarks')]
lexer-fresh:
    bash candidates/lexer-replay/restore.sh lexer-fresh

# Replay cold service, instance and Cargo evidence from the three captured run directories.
[group('benchmarks')]
[positional-arguments]
delivery-audit source lexer package:
    python3 -Bu candidates/delivery-audit/run.py "$1" "$2" "$3"

# Reconcile multicrate traces, original Cargo artifacts and MIR exports offline.
[group('benchmarks')]
[positional-arguments]
throughput-audit small medium large package artifacts inline:
    python3 -Bu candidates/throughput-audit/run.py "$1" "$2" "$3" "$4" "$5" "$6"

# Reconcile native linker products, Cargo timings, runtime and cleanup switches.
[group('benchmarks')]
[positional-arguments]
link-audit artifacts first repeat quality runtime linker fresh:
    python3 -Bu candidates/throughput-audit/link.py "$1" "$2" "$3" "$4" "$5" "$6" "$7"

# Check both raw-source executable schedules under CUDA memcheck and redirect a leaf call.
[group('benchmarks')]
executable-device-audit: whole-worker
    python3 -Bu candidates/executable-audit/check_device.py

# Recompute the three Cargo screens from unpacked evidence on any development host.
[group('benchmarks')]
[positional-arguments]
executable-audit cargo scan discovery:
    python3 -B candidates/executable-audit/replay.py "$1" "$2" "$3"

# Batch untyped lexer, itertools and serde_core graphs from a GX10 stock profile.
[group('benchmarks')]
[positional-arguments]
resident-generics stock:
    python3 -Bu candidates/resident-generics/run.py "$1"

# Compare concurrent subtree parsing with one parser per original Rust owner on GX10.
[group('compiler')]
lexer-source-split-worker:
    mkdir -p runs/lexer-source-split
    g++ -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-source-split/worker.cu -o runs/lexer-source-split/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-source-split/worker.cu -o runs/lexer-source-split/gpu
    mkdir -p runs/lexer-source-arms
    g++ -DARM_SCHEDULE -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-source-split/worker.cu -o runs/lexer-source-arms/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -DARM_SCHEDULE -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-source-split/worker.cu -o runs/lexer-source-arms/gpu

# Retain the prepared TASK-185 run on GX10 as the independent stock-checked control.
[group('benchmarks')]
[positional-arguments]
lexer-source-split reference: lexer-source-graph-worker lexer-source-split-worker
    python3 -Bu candidates/lexer-source-split/experiment.py "$1"

# Solve stock non-lexical lifetime graphs for three complete GX10 release units.
[group('benchmarks')]
[positional-arguments]
resident-regions stock:
    python3 -Bu candidates/resident-regions/experiment.py "$1"

# Build the pinned borrow checker provider and run all five clean release programs on GX10.
[group('benchmarks')]
live-regions:
    python3 -Bu candidates/live-regions/experiment.py

# Profile the pinned CPU borrow checker inside each GX10 release library build.
[group('benchmarks')]
[positional-arguments]
borrow-phases stock:
    python3 -Bu candidates/borrow-phases/profile_units.py "$1"

# Run the pinned MIR visitor with batched CUDA type relations on GX10.
[group('benchmarks')]
mir-relations:
    python3 -Bu candidates/mir-relations/run.py

# Attribute CPU MIR visitor time to proof, normalization and structural checks.
[group('benchmarks')]
[positional-arguments]
visitor-costs stock:
    python3 -Bu candidates/borrow-phases/profile_units.py "$1" visitor

# Prove independent MIR clauses for all bodies together before rustc code generation.
[group('benchmarks')]
crate-proofs:
    python3 -Bu candidates/crate-proofs/run.py

# Measure CPU proof time represented by eligible vs retained MIR clauses.
[group('benchmarks')]
proof-costs:
    python3 -Bu candidates/crate-proofs/costs.py

# Resolve generic MIR proof goals and consume GPU lifetime obligations in rustc.
[group('benchmarks')]
mir-goals:
    python3 -Bu candidates/mir-goals/run_goals.py

# Batch call-site HIR reborrows and compare with native MIR proof execution.
[group('benchmarks')]
hir-reborrow:
    python3 -Bu candidates/hir-reborrow/run_hir.py

# Compare pinned next-solver well-formedness on CPU and CUDA during clean Cargo builds.
[group('benchmarks')]
hir-fulfillment:
    python3 -Bu candidates/hir-fulfillment/run_selection.py

# Check structural reference goals on CUDA and reconcile rustc lifetime effects.
[group('benchmarks')]
hir-outlives:
    python3 -Bu candidates/hir-outlives/run_outlives.py

# Batch structural declaration and body checks through one rustc proof barrier.
[group('benchmarks')]
hir-declarations:
    python3 -Bu candidates/hir-declarations/run_declarations.py

# Build raw control flow compilers on GX10.
[group('benchmarks')]
lexer-flow-worker:
    mkdir -p runs/lexer-flow
    g++ -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-flow/worker.cu -o runs/lexer-flow/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-flow/worker.cu -o runs/lexer-flow/gpu

# Compare native cursor methods with a stock Rust caller on GX10.
[group('benchmarks')]
lexer-flow: lexer-flow-worker
    python3 -Bu candidates/lexer-flow/experiment.py

# Batch live rustc Sized and MetaSized obligations alongside HIR and MIR proofs.
[group('benchmarks')]
hir-sized:
    python3 -Bu candidates/hir-sized/run_sized.py

# Resolve generic caller bounds and associated types during live rustc selection.
[group('benchmarks')]
hir-bounds:
    python3 -Bu candidates/hir-bounds/run_bounds.py

# Compare crate-wide GPU method forwarding with both CPU controls.
[group('benchmarks')]
hir-bodies:
    python3 -Bu candidates/hir-bodies/run_bodies.py

# Build raw token graph compilers on GX10.
[group('benchmarks')]
lexer-streams-worker:
    mkdir -p runs/lexer-streams
    g++ -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-streams/worker.cu -o runs/lexer-streams/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-streams/worker.cu -o runs/lexer-streams/gpu

# Compare native token streams with a stock Rust caller on GX10.
[group('benchmarks')]
lexer-streams: lexer-streams-worker
    python3 -Bu candidates/lexer-streams/experiment.py

# Build warp-parallel token graph compilers on GX10.
[group('benchmarks')]
lexer-streams-parallel-worker:
    mkdir -p runs/lexer-streams-parallel
    g++ -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-streams-parallel/worker.cu -o runs/lexer-streams-parallel/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-streams-parallel/worker.cu -o runs/lexer-streams-parallel/gpu

# Compare warp-parallel token streams with a stock Rust caller on GX10.
[group('benchmarks')]
lexer-streams-parallel: lexer-streams-parallel-worker
    python3 -Bu candidates/lexer-streams/experiment.py --parallel

# Build source iterator compilers on GX10.
[group('benchmarks')]
lexer-iterator-source-worker:
    mkdir -p runs/lexer-iterator-source
    g++ -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-iterator-source/worker.cu -o runs/lexer-iterator-source/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-iterator-source/worker.cu -o runs/lexer-iterator-source/gpu

# Compare captured iterators with a stock Rust caller on GX10.
[group('benchmarks')]
lexer-iterator-source: lexer-iterator-source-worker
    python3 -Bu candidates/lexer-iterator-source/experiment.py

# Build escape scanner compilers on GX10.
[group('benchmarks')]
lexer-escapes-worker:
    mkdir -p runs/lexer-escapes
    g++ -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-escapes/worker.cu -o runs/lexer-escapes/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-escapes/worker.cu -o runs/lexer-escapes/gpu

# Compare escape scanners with a stock Rust caller on GX10.
[group('benchmarks')]
lexer-escapes: lexer-escapes-worker
    python3 -Bu candidates/lexer-escapes/experiment.py

# Build literal result compilers on GX10.
[group('benchmarks')]
lexer-literal-results-worker:
    mkdir -p runs/lexer-literal-results
    g++ -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-literal-results/worker.cu -o runs/lexer-literal-results/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-literal-results/worker.cu -o runs/lexer-literal-results/gpu

# Compare literal results with a stock Rust caller on GX10.
[group('benchmarks')]
lexer-literal-results: lexer-literal-results-worker
    python3 -Bu candidates/lexer-literal-results/experiment.py

# Build CUDA module index and CPU scan workers on GX10.
[group('benchmarks')]
lexer-module-index-worker:
    mkdir -p runs/lexer-module-index
    g++ -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-module-index/worker.cu -o runs/lexer-module-index/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-module-index/worker.cu -o runs/lexer-module-index/gpu

# Compare CUDA module indexing against linear lookup on GX10.
[group('benchmarks')]
lexer-module-index: lexer-literal-results-worker lexer-module-index-worker
    python3 -Bu candidates/lexer-module-index/experiment.py

# Build warp dependency and CPU scan workers on GX10.
[group('benchmarks')]
lexer-warp-dependencies-worker:
    mkdir -p runs/lexer-warp-dependencies
    g++ -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-warp-dependencies/worker.cu -o runs/lexer-warp-dependencies/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-warp-dependencies/worker.cu -o runs/lexer-warp-dependencies/gpu

# Compare warp dependency masks against repeated IR scans on GX10.
[group('benchmarks')]
lexer-warp-dependencies: lexer-module-index-worker lexer-warp-dependencies-worker
    python3 -Bu candidates/lexer-warp-dependencies/experiment.py

# Build GPU and CPU string callback workers on GX10.
[group('benchmarks')]
lexer-string-callbacks-worker:
    mkdir -p runs/lexer-string-callbacks
    g++ -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-string-callbacks/worker.cu -o runs/lexer-string-callbacks/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-string-callbacks/worker.cu -o runs/lexer-string-callbacks/gpu

# Check generated Rust string callbacks against stock on GX10.
[group('benchmarks')]
lexer-string-callbacks: lexer-string-callbacks-worker
    python3 -Bu candidates/lexer-string-callbacks/experiment.py

# Test every lexer export and fresh derives against independent Rust probes on GX10.
[group('benchmarks')]
lexer-owner-parity: lexer-string-callbacks-worker
    python3 -Bu candidates/lexer-owner-parity/experiment.py

# Build CUDA delimiter searches and the unchanged CPU control on GX10.
[group('benchmarks')]
lexer-warp-delimiters-worker:
    mkdir -p runs/lexer-warp-delimiters
    g++ -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-warp-delimiters/worker.cu -o runs/lexer-warp-delimiters/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-warp-delimiters/worker.cu -o runs/lexer-warp-delimiters/gpu

# Compare complete resident requests and verify generated artifacts.
[group('benchmarks')]
lexer-warp-delimiters: lexer-string-callbacks-worker lexer-warp-delimiters-worker
    python3 -Bu candidates/lexer-warp-delimiters/experiment.py

# Build the shared-memory source compiler and CPU control on GX10.
[group('benchmarks')]
lexer-shared-bodies-worker:
    mkdir -p runs/lexer-shared-bodies
    g++ -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-shared-bodies/worker.cu -o runs/lexer-shared-bodies/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-shared-bodies/worker.cu -o runs/lexer-shared-bodies/gpu

# Compare shared and global body storage, including a separate device clock trace.
[group('benchmarks')]
lexer-shared-bodies: lexer-warp-delimiters-worker lexer-shared-bodies-worker
    python3 -Bu candidates/lexer-shared-bodies/experiment.py

# Build the cooperative match compiler and its CPU control on GX10.
[group('benchmarks')]
lexer-match-arms-worker:
    mkdir -p runs/lexer-match-arms
    g++ -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-match-arms/worker.cu -o runs/lexer-match-arms/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-match-arms/worker.cu -o runs/lexer-match-arms/gpu

# Compare ordered and cooperative lowering on the same input and terminal artifact.
[group('benchmarks')]
lexer-match-arms: lexer-shared-bodies-worker lexer-match-arms-worker
    python3 -Bu candidates/lexer-match-arms/experiment.py

# Build the parallel lexical lookup worker and CPU control on GX10.
[group('benchmarks')]
lexer-local-bindings-worker:
    mkdir -p runs/lexer-local-bindings
    g++ -x c++ -std=c++17 -O3 -Wall -Wextra -Werror candidates/lexer-local-bindings/worker.cu -o runs/lexer-local-bindings/cpu
    PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -std=c++17 -O3 -arch=sm_121 -lineinfo candidates/lexer-local-bindings/worker.cu -o runs/lexer-local-bindings/gpu

# Compare early parallel resolution with ordered lookup in the source compiler.
[group('benchmarks')]
lexer-local-bindings: lexer-shared-bodies-worker lexer-local-bindings-worker
    python3 -Bu candidates/lexer-local-bindings/experiment.py

# Build the raw four-crate graph with matched CPU and CUDA implementations.
[group('benchmarks')]
graph-source-worker:
    bash candidates/graph-source/build.sh

# Measure clean publication of a freestanding Linux executable on GX10.
[group('benchmarks')]
graph-source: graph-source-worker
    timeout 600s python3 -Bu candidates/graph-source/experiment.py

# Measure native output from E-84ab5ddc against archived E-4c7817c5 programs.
[group('benchmarks')]
lexer-runtime-profile:
    timeout 120s python3 -Bu candidates/lexer-runtime/profile.py

# Build the register and aggregate code generator for the four-crate graph.
[group('benchmarks')]
lexer-runtime-worker:
    mkdir -p runs/lexer-runtime
    make -j2 -f candidates/lexer-runtime/Makefile

# Validate all graph edits and measure the generated programs on one GX10 core.
[group('benchmarks')]
lexer-runtime: lexer-runtime-worker
    timeout 600s python3 -Bu candidates/lexer-runtime/experiment.py

# Fuse keyword checks into the resident token index, keeping the prior GPU control.
[group('benchmarks')]
graph-ident-worker: lexer-runtime-worker
    mkdir -p runs/graph-ident
    make -j2 -f candidates/graph-ident/Makefile

[group('benchmarks')]
graph-ident: graph-ident-worker
    timeout 600s python3 -Bu candidates/graph-ident/experiment.py

# Test mapped transfers across independent builds with identical compiler objects.
[group('benchmarks')]
graph-mapped-worker: graph-ident-worker
    mkdir -p runs/graph-mapped
    make -j2 -f candidates/graph-mapped/Makefile

[group('benchmarks')]
graph-mapped: graph-mapped-worker
    timeout 600s python3 -Bu candidates/graph-mapped/experiment.py

# Retain a stable owner order while allocating records only for definitions.
[group('benchmarks')]
graph-owners-worker: graph-mapped-worker
    mkdir -p runs/graph-owners
    make -j2 -f candidates/graph-owners/Makefile

[group('benchmarks')]
graph-owners: graph-owners-worker
    timeout 600s python3 -Bu candidates/graph-owners/experiment.py
