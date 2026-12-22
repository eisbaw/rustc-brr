# Publishing a native Rust iterator

Run `nix-shell --run 'just lexer-publication'` on GX10 after preparing
the [paired compilers](../typed-declarations/) and the measurement
tools. This private research profile pins the upstream sysroot, compiler
version, AArch64 Linux layout, aborting panic strategy and Unicode
dependency. Changes to any of these require revalidation.

The [worker](worker.cu) runs the [resolved iterator](../iterator-fused/)
pipeline with a Rust calling convention. The constructor returns the two
words of the captured slice in x0 and x1. The closure takes the mutable
environment in x0 and writes a 32-byte optional token through x8. The
device packs nested literal tags, niche values, payloads and lengths.
The two identifier predicates already handle ASCII locally. Their calls
go directly to the pinned Rust Unicode table functions.

The terminal result contains the ELF and an IPB1 record. The first 18
little-endian words identify the format, constructor, opaque type,
closure, four local types, four core items, closure kind and capture,
two ABI sizes and Unicode dependency. A source fingerprint covers lib.rs
and cursor.rs. The GPU also places 32 interleaved checksums of the whole
QIN4 and ICD1 packet before the ELF section table. They detect stale
objects in this trusted experiment. They do not authenticate the input.
The harness checks the source snapshot around projection and retains the
exact packet for verification.

The [publisher](../resident-mir/rust/compiler/rustc_driver_impl/src/gpu/whole/library/iterator.rs)
parses a second time and resolves projected declarations on CPU. It
keeps the original opaque binder, removes derives and makes first_token
a private declaration. It maps the checked shape to a concrete FromFn
closure with a moved slice, publishes both symbols and uses rustc's host
metadata encoder. Guards reject local body analysis, MIR and host
monomorphization. The publisher still uses host declaration queries,
including lifetime resolution, ADT definitions and signature types.
The exported closure instance is concrete. Generic MIR export, complete
borrow checking, unwind behavior and the full library remain open.

The [experiment](run.py) records the full encoder's table writes, exports,
allocations and provider counts on a separate ordinary fork build using
its own sysroot. Stock consumers use only the upstream sysroot. Both
standalone and combined emission are checked. Traces and forced failures
are separate from timing. The five publication observations after warmup
use fresh processes with `-Ztime-passes`. Generation time is part of the
metadata interval. The paired CPU and CUDA compiler samples exclude the
projection and publisher. No Cargo latency estimate follows from these
isolated costs.
