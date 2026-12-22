# Device register forwarding and block layout

Prepare the [resident driver](../iterator-driver/) on GX10. After syncing
and pinning the sources, run `nix-shell --run 'just iterator-quality'`.
The [experiment](run.py) builds the original and optimized workers for
both the matched CPU control and CUDA. Both policies consume the same
host-typed image of the unmodified library. They emit the private
[iterator ABI](../lexer-iterator/) for the same 29 reachable definitions.

One extra [pass](optimize.cuh) runs between selection and layout on
the device. One block processes each live body. The lanes examine the
selector's AArch64 fragments and record predecessor and escape facts.
A bounded backward search across unique predecessors replaces stack
loads with moves or removes redundant loads. Stores to unused slots
are dropped. A single lane orders fragments by preferred successor,
then lanes remove jumps to the following fragment and update edges.
The regular sizing and encoding passes finish the object.

The pass relies on the private selector's register, addressing and
branch conventions. It only forwards direct 64-bit transfers in the
lower 32 KiB of a frame, preserves address-taken slots and stops at
calls and unknown instructions. This is specific to the pinned inputs.
SP access counts include ordinary locals and ABI traffic as well as
temporaries. They cannot identify allocator spills in isolation.

The screen exercises original and edited iterators plus invalid
lifetime and loan cases. A separate Nsight replay checks the transfer
boundary and native bytes. Clean Cargo runs use isolated empty targets,
one warmup and three randomly ordered groups. The first resident build
includes service startup. The steady measurements exclude it. Each Cargo
program timing includes process launch and scans 2,048 copies on one
core. A separate path copy checks changes and repair through Cargo.
Host rustc still supplies inference, metadata and the calling adapter.
