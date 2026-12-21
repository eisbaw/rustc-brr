# Resident MIR optimization through native ELF

This candidate moves the [whole-rlib backend](../whole-backend/README.md)
earlier in rustc. One selected library sends its full indexed mono-item image,
including the constant tables, through one upload. There is no host read of
the optimized MIR. The same allocation feeds AArch64 instruction selection,
layout, relocation and ELF generation. The final publication includes the
object, its length header and 48 bytes of optimizer counters.

## Reproduce

Follow the whole-backend instructions for Nix, bundle setup, GX10 checkout
alignment, source pinning and the matched release compiler. Rebuild the worker
when changing the fork or its wire format. On GX10 run

```sh
just resident-opt
```

For direct compilation use the matched fork and an explicit crate name and
rlib output. The opt-in applies to a single crate, including all its native
codegen units.

```sh
RUSTC_GPU_WHOLE=example RUSTC_GPU_OPTIMIZE=1 RUSTC_GPU_BACKEND="$PWD/runs/whole" \
    runs/candidate/rust/build/host/stage1/bin/rustc \
    -O --edition=2021 --crate-name example -Cembed-bitcode=no --crate-type=rlib lib.rs
```

Omit `RUSTC_GPU_OPTIMIZE` for the late GPU path. Select
`RUSTC_GPU_BACKEND=llvm` at either cut for the matched CPU control. All four
settings disable inferred cross-crate inlining of the selected library so the native
exports are present. The pristine CPU build uses its usual inlining policy.

## What moved

The driver sets the pass overrides in
`compiler/rustc_driver_impl/src/lib.rs` before compilation. Both early modes
disable 18 optional pass entries including GVN, SSA range propagation, copy
and dataflow constant propagation, both dead store eliminations, jump
threading, destination propagation and late simplifications. These entries
are a cut through the pass schedule. The device implements a subset of those
optimizations and has its own dataflow and code quality tradeoffs. The host
still parses, type checks, borrow checks, builds MIR, inlines, runs required
passes and final CFG cleanup, evaluates constants, collects mono items,
serializes the program, creates metadata and archives the object. The final
link remains on the host.

The `optimize` kernel assigns one CUDA block per item. Within a function
lanes advance independent MIR blocks. The pass pipeline includes

1. Forward equal-width copies and literals with a bounded 32-instruction
   search inside each block. Check for intervening assignments to the source.
   Fold unsigned operations up to 64 bits, resolve known branches and discharge
   proved assertions. Keep wide bit operations for two-limb lowering.
2. Propagate reachable edges from entry to a fixed point. Reject an object
   with any unresolved reachable assertion. This prototype cannot emit Rust
   panic paths.
3. Solve backward liveness across loops and joins using alternating generations
   of eight-word local sets. Ignore operands of dead pure assignments, retain
   calls for side effects, then remove dead stores, unreachable code and
   unconditional jumps to the following block.
4. Compact used local slots while keeping ABI positions fixed. Rewrite
   definitions, operands, address indices and local types. Instruction indices
   stay stable because removed operations emit zero words after the prologue.

The native worker accepts two request headers, GPU1 and GPU2. GPU2 selects
the resident optimizer. Local byte slices occupy two limbs. Operand tag 6
reads length, tag 7 carries a local array and length, and tag 2 can carry a
direct static address and length. Operation 22 is a checked edge and 23 is
unreachable. Both modes use a deterministic 128-thread prefix scan for ELF
layout. It composes aligned static spans in declaration order. The harness
replays the same request with `GPU_SERIAL_PLAN=1` for a byte-exact comparison.

## Reading the measurements

Each run writes a fresh `runs/resident-opt-*` directory. It records compiler
identities, input and ELF digests, Nsight Systems replays, kernel grids, transfer
sizes, cold rustc and worker times, linked consumer times and Cargo checks.
The six event intervals cover upload, optimization, lowering, layout, emission
and publication. In late mode the empty optimization interval measures event
overhead. The launch trace separately measures kernel execution. Worker wall
time includes program startup, CUDA context, allocations, framing and teardown.
The one-shot rustc and Cargo timings are diagnostics. The Cargo test compiles
only the unmodified unicode-ident dependency on GPU, using O3 for this host
dependency in both modes. The rest of the graph uses LLVM.

Checks cover the entire Unicode scalar range, a 1,026-item table and loop
library with an independent arithmetic oracle, a constant branch and all
128 shift positions, changed table data, stale and damaged replies, invalid
call arguments, unsupported wide operations and an unprovable divisor check.
The whole-backend limits on types, calls, frame size and static data still
apply. There is no fallback for an unsupported selected library.
