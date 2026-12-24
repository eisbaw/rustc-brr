# Register allocation for whole libraries

Run `just whole-regalloc` in the GX10 Nix shell after
[preparing both compilers and registry inputs](../../docs/gpu-experiments.md#run-the-whole-crate-checks).
The allocator runs by default in both selectors. Setting `GPU_STACK_ONLY`
to **any** value, including `0`, selects the older spill-everything control.
Use separate fresh targets. This worker setting is outside Cargo's freshness
keys. Measurements isolate all build directories and check the worker setting
and stack-only replay of the same captured bytes.

## How it works

The same CUDA block that selects instructions first solves liveness for one
complete function. Each lane scans a basic block, recording uses before
definitions, kills and local intervals. Parallel lanes solve live sets by
word until convergence, with separate read and write generations. Live-in
and live-out sets extend ranges across jumps, fallthroughs and backedges.
An interval that survives a call can use only nonvolatile registers or a
spill slot. Address-taken, partially projected and aggregate destinations
retain their original storage. A register-resident pair has two consecutive
registers.

The block sorts intervals by start and local index. One lane assigns
registers in that order. The scalar selector has x3–x8 available and the
typed selector has x8. Both can save x19–x28, pushed in pairs before the
existing frame prologue and restored in reverse order after the epilogue.
The frame still reserves the original local slots. There is no live-range
splitting or move coalescing. The 1,024-local bound and 64 MiB image limit
keep the packed sort keys within 32 bits. Scratch storage uses 512 bytes
per instruction as an upper bound for block sets and about 20 KiB of
allocator shared state per CUDA block. All steps run inside the device
lowering kernel, with no intermediate host transfer.

## Results and limitations

Hyp H-3c740b3c records the pinned GX10 run at
`runs/whole-regalloc-gjl2rd35`. The clients time native loops with inputs
and output checks outside the clock. Ten paired trials follow an excluded
warmup. Each shuffled four-way order has a reversed partner. Runtime ratios
below one favor the allocator. The checker stores the samples, bootstrap
intervals, archive and executable sizes, static instruction counts, single
cold rustc timings and Nsight Systems replays. Static SP-relative counts
exclude typed accesses via address temporaries such as x15.

| Client | Allocated / stack | Allocated / pristine LLVM |
| --- | ---: | ---: |
| unicode-ident | 0.477 | 13.72 |
| 1,026-item table | 0.361 | 2.48 |
| adler2 | 0.633 | 21.83 |
| Mutable state | 0.643 | 12.09 |

The Unicode client covers every scalar against the pinned package's UCD
range tables. The other independent checks cover arithmetic, split Adler
updates, mutable slices, aggregates and panic locations. The pressure test
checks all five save and restore pairs and single-register spills. An
assembly caller holds ten distinct sentinels in x19 through x28 across
the actual function call. The original corrupted input assignment caused
the linked client to disagree on 255 of 256 inputs.
Another 256 cases reread an escaped local after a mutating call.

The allocator removed 92 of 104 SP-relative memory instructions in
`is_xid_start`. Its instruction count increased from 218 to 228. The
quality gate fails against both LLVM controls in every case. The pristine
Unicode control can inline functions into the client. The matched LLVM
control uses the selected library's inlining and MIR settings. A matching
flat CPU algorithm control is unavailable. These are native program
comparisons and single compilation diagnostics outside the Cargo suite.
