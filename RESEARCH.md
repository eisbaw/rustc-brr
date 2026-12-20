# Research aim

Can we cut the time from a Rust source change to a correct native program by moving the compiler's middle end and backend together onto the GPU? Start with large clean release builds on GX10. Then find the smallest edit and crate graph where the same approach still pays.

Our first target is **2× faster clean release builds** across a fixed real-world suite. Pursue **5× across the suite and 10× on large individual builds**. The [synthetic scaling measurements](candidates/flat-cpu/README.md#independent-exports) cover a subset of Rust. A clean release speedup across the real suite remains unproven. A win must preserve correctness, usable incremental builds and the performance of the programs developers ship. See the [PRD](PRD.md) for the comparison rules.

## What could make it work

Replace the entire runtime compilation region in one design. Express many functions at once as indexed data. Keep that data on the GPU across optimization, instruction selection, register allocation and emission. Schedule large functions internally and batch small ones. The CPU supplies Rust semantic facts and consumes native objects. Measure the cost of each crossing, even on shared memory.

The original discussion motivates the experiment. Its GCC numbers and historical Rust profiles cannot establish the fraction available to accelerate on GX10. Starting before MIR optimization lets us change rustc's internal interfaces and avoid paying for a full LLVM IR conversion first.

## Questions that can change the design

1. **How much time can disappear?** Replay the observed dependency graph with eligible work removed. If a fraction `f` of serial time disappears, the ceiling is `1 / (1 - f)`. A 5× result requires at least 80% removable time even with free GPU work. Parallel builds can change critical path, so also recalculate the schedule. If the ceiling is low, look for earlier work or dependencies we can remove.
2. **Does residency survive real Rust?** Count the layout, trait, constant and metadata requests that reach back into rustc. Measure the total cost of packing, synchronization and device execution for a complete build.
3. **Which changes earn the speedup?** Run the same flat representation on many CPU cores. A faster layout is useful even if the device adds little. Report each contribution.
4. **Can batching rescue small units?** Measure the trade between a fuller GPU and a crate that delays its dependents. Include a cold first process and the warm edit loop.

Each question has a falsifiable claim and planned experiment in Hyp. Record surprises before explaining them. Let a losing candidate tell us which assumption failed, retain the reproducer, then move quickly to the next design.
