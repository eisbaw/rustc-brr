# Iterator inference from resolved Rust declarations

Use `nix-shell --run 'just iterator-infer'` on GX10 after preparing
the [pinned compilers](../typed-declarations/) and the pristine
stage0-sysroot. The [screen](run.py) builds an [empty-crate reader](core.rs)
and verifies the exact external inventory before running the experiment.
Reader construction and the inventory run are separate setup costs.

The fork parses, expands and resolves the original Rust library. Each
submission carries canonical QIN4 followed by eight little-endian words.
These are an ICD1 tag, the core declarations of from_fn and FnMut, and
implementation identifiers for Iterator on FromFn, Index on str,
SliceIndex on the usize range, Iterator on Chars and Clone on Chars.
[Schema validation](worker.cu) checks this inventory on the device.
Dropping the range implementation invalidates the schema as a whole.
The [declaration rules](declarations.cuh) and [method rules](methods.cuh)
are specialized to the checked core and the lexer vocabulary.

The [solver](check.cuh) executes independent root checks in parallel.
A root includes its nested closure and walks its own inference stack
serially. The solver checks the moved slice, its mutation and the
Option return. It constructs the closure signature, substitutions,
adjustments and capture records before the regular
[iterator compiler](../lexer-iterator/) checks the opaque bound, lowers
and emits the private AArch64 object. This is a finite solver. It cannot
check general trait programs, all Rust lifetime rules or the whole
library. The first whole-library refusal is the generated formatting
trait method at owner 129 in the pinned input.

Each ordinary CUDA invocation has one upload and one terminal result.
An independent diagnostic invocation reads extra internal tables for
offline comparison with typed QIN5. The validator compares the 29
emitted definitions and one constant, checking type structure, field
and method choices, captures, adjustments and instructions. Pristine
THIR and linked iterator streams supply independent controls. Further
checks cover a closure edit, a borrowed capture, an impossible lifetime,
a conflicting loan, forbidden host queries and omitted dependencies.

Fresh-process times include projection, attaching declaration identities,
worker startup and object generation. Warm worker repeats exclude host
projection and allocation. Linking the private caller and executing it
are measured separately. The experiment does not emit Cargo metadata.
