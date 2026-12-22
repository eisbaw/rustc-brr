# Research aim

Can we shorten Rust builds by running the compiler natively on the GPU, from source analysis through object emission? Start with clean release builds on GX10. Then find the smallest edit and crate graph where the same approach still pays.

The research target is **10× lower end-to-end wall time** than pristine CPU rustc on GX10. Count Cargo launch through the completed native link, including cold worker startup. Keep **2× across the fixed suite** as the first milestone. Also compare the same algorithms on CPU to isolate the benefit of GPU execution. The [synthetic scaling measurements](candidates/flat-cpu/README.md#independent-exports) cover a subset of Rust. A clean release speedup across the real suite remains unproven. A win must preserve correctness, usable incremental builds and the performance of the programs developers ship. See the [PRD](PRD.md) for the comparison rules.

## What could make it work

The target is a native port of rustc from Rust source to usable metadata and
machine code. Start with the original Rust compiler's query providers. The
[GX10 stage replay](hyp/evidence/E-c230042b-52bc-406a-a46c-af69d456257b.md)
identifies a large opportunity before LLVM. On the observed schedule, removing
all LLVM optimization and emission projected 1.152× across five builds. Removing
all named analysis and backend work together projected 2.839×. A real port
must still pay its own costs. The latter scenario assumes coverage across all
compiler units. Measure that coverage before using the estimate to select a compiler boundary.

Find which bodies can run independently across and within crates. Keep
queries, inference state, borrow checking, MIR, specialization and code
generation in one indexed device representation. Account for work forced
before the selected boundary and for the moment when metadata releases
another crate. Compare a resolved input with an explicitly host-typed input.
Keep the same compiler algorithms runnable on CPU to isolate the value of
GPU scheduling.

The [warm object test](hyp/evidence/E-5b056ec5-95cb-4e51-aaa9-b307eb495874.md)
is the reason for that control. A restricted compiler translated 8,192
generated functions 16.47× faster than materialized rustc on GX10. Its CPU
schedule already achieved 14.81×. The paired advantage of GPU execution over
that schedule was 1.11×. Only an end-to-end comparison can establish the
value to Cargo users.

The original discussion motivates the experiment. Its GCC numbers and historical Rust profiles cannot establish the fraction available to accelerate on GX10. Starting before MIR optimization lets us change rustc's internal interfaces and avoid paying for a full LLVM IR conversion first.

## Questions that can change the design

1. **How much time can disappear?** Replay the observed dependency graph with eligible work removed. If a fraction `f` of serial time disappears, the ceiling is `1 / (1 - f)`. A 5× result requires at least 80% removable time even with free GPU work. Parallel builds can change critical path, so also recalculate the schedule. If the ceiling is low, look for earlier work or dependencies we can remove.
2. **Does residency survive real Rust?** Count the layout, trait, constant and metadata requests that reach back into rustc. Measure the total cost of packing, synchronization and device execution for a complete build.
3. **Which changes earn the speedup?** Run the same flat representation on many CPU cores. A faster layout is useful even if the device adds little. Report each contribution.
4. **When does batching help?** Compare independent streams with one kernel per stage across crates. Vary the size distribution. Measure queue delays and the earliest useful result as well as total throughput.
5. **How should functions refer to their data?** Compare 32-bit indices and direct device pointers to instructions, block maps and types. Count construction, memory footprint and access cost on the same inputs.

Each question has a falsifiable claim and planned experiment in Hyp. Record surprises before explaining them. Let a losing candidate tell us which assumption failed, retain the reproducer, then move quickly to the next design.
