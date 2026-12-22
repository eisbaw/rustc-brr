# A resident final linker for the real compiler benchmark

On GX10, provide the full directory from an [original Cargo
journey](../original-journey/) with its targets and sysroot intact.

```bash
nix-shell --run 'just program-link /absolute/path/to/original-program-...'
```

This replays a completed compilation's objects. The [GNU
control](../program-runtime/) uses the same standard library, application
objects, allocation policy and formatting address adaptation. The GNU
driver also brings its usual C startup objects. The experimental linker
emits its own entry calling the system C runtime. It accepts a narrow
set of trusted ELF inputs from this pinned toolchain.

The service reads the pinned Rust standard library, libgcc_s and libc
once. Each request packs an application object and three complete archives
without a CPU symbol table or link map. CUDA selects archive members,
catalogs definitions, resolves symbols against the input objects and the
runtime export tables, constructs a position-independent executable,
copies sections, applies relocations and indexes the unwind frames.
Only the final image and status return. The CPU control runs those same
passes serially. Archive selection and dynamic layout still use one
GPU thread each. The executable runs on an AArch64 CPU with its
declared runtime paths.

The script exercises a normal main and an acquired-input panic probe.
It checks actual loader bindings, forces both main and the lexer entry to
trap in separate copies, verifies unwind index order and rejects
malformed records. Profile runs are separate from timing. Cold time
includes process launch through exit, with output availability recorded
separately. Persistent wall time covers sending paths through receipt of
the completed file response, including file reads and writes. Compare
against both controls. Three shuffled groups after warmup are a screen.
The benchmark does not include Cargo, input compilation or application
object generation.
