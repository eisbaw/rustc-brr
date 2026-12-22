# Resolved Rust expressions to native AArch64

TASK-067 is open. The complete pinned lexer still fails analysis. No
partial object, rlib or metadata is emitted on that path. The smaller
programs below exercise actual AArch64 code linked by an independent
stock Rust consumer through explicit extern declarations.

## Reproduce

On the prepared GX10 host use the [QIN1 setup](../query-input/README.md)
with the existing incremental development compiler directory. From the
repository root run

```sh
nix-shell --run 'just build'
nix-shell --run 'just query-input'
nix-shell --run 'just resident-analysis'
```

[run.py](run.py) records commands, extra environment, output and process
wall times under a fresh `runs/resident-analysis-*/`. It uses the frozen
registry sources for rustc_lexer 0.1.0 and unicode-xid 0.2.6. Source flags
are Rust 2018, one CGU, `-O -Cpanic=abort -Cembed-bitcode=no`. Stock and
development builds use their own sysroots and separately built dependencies.
The stock controls include both ordinary rlib and object-only emission.
They run independently and supply no compiler input to this candidate.

## Boundary

The CPU runs rustc through expansion, resolution and HIR lowering. The
[driver extension](../resident-mir/rust/compiler/rustc_driver_impl/src/query_input/syntax.rs)
adds syntax only when `RUSTC_GPU_QUERY_SYNTAX` is set. QIN2 extends the
QIN1 nine-word header with operand and import counts. After the file table
come one five-word record per node (edge offset, count and three tag-specific
payload words), ordered dense operand IDs, seven-word imported declarations
and the string pool. For example, an if has condition, then and else edges.
A function has pattern and type pairs followed by result and generic
parameters. Payloads distinguish unsuffixed integers, binding modes and
borrow syntax. Original QIN1 tables still carry spans, resolved paths,
owner identities, body and closure links.

The fork stops before normal host analysis. The profile diagnostic
records actual provider names for the complete lexer and scalar test in
`providers.json`. A separate fault deliberately forces the local
`typeck_root` provider before publication and must fail without an image.
The worker has no rustc callback, sysroot or query protocol. The driver
and worker are separate processes connected by a file. This makes the
source-to-object timing include that file handoff.

1. [infer.cuh](infer.cuh) runs 12 double-buffered sweeps per HIR owner
   with 128 threads. It propagates primitive types across parameter,
   binding, expression and operand edges even where another part of a
   function requires unsupported analysis. Unsolved expressions remain
   unknown. These partial facts precede adjustments and method selection.
2. [analysis.cuh](analysis.cuh) uses one active thread per inference root
   with a private binding stack and typed instruction arena. It checks
   expected types, specializes local calls by inlining, checks moves and
   emits conditional drops on symbolic paths. Scalar specializations
   eliminate those drops. A move closure with immutable scalar captures
   and one invocation is inferred in the enclosing root. A separate
   pass distributes loan checks over operations. Direct mutable loans of
   scalar locals end on their last indirect access. A loan crossing a
   control edge is rejected conservatively.
3. [native.cuh](native.cuh) plans the whole object after checking every
   body. Parallel threads select AArch64 instructions by operation. Each
   operation has one stack slot and a fixed instruction budget. A single
   mapped publication kernel returns status and the final ELF bytes.
   All kernels run on one stream with one input upload and one terminal
   synchronization. An extra diagnostic invocation reads type seeds,
   MIR, substitutions and root intervals after timing.
4. The CPU writes the object. Stock rustc compiles and links the test
   caller. The scalar controls compare inferred substitutions and
   conditional drops to pristine MIR. They exercise both paths of
   branches, local loan reuse, an inlined closure, arithmetic overflow
   with release flags and full-width integer literals. The overlap case
   compares the primary E0499 byte range. A wrong return type must fail
   both compilers. CPU and CUDA schedules must agree byte for byte on
   checked instructions and any published ELF.

## Scope of verification

The full-crate and reduction runs use the same compiler. The runner
extracts the original `is_whitespace`, `is_id_start`, `is_id_continue`
functions and the fieldless `Mode` enum with its three methods into
separate test crates. The enum reduction omits the derive attribute.
Its CPU adapter calls stock Rust methods on the four variants. Its native
adapter passes their declaration-order tags as u8. This does not establish
Rust ABI equivalence for arbitrary enums. The classifier tests compare
the whitespace set and two identifier bits for each of the 1,112,064
Unicode scalar values. The scalar exercise uses 65,536 arithmetic inputs
and a separate model in [caller.rs](caller.rs).

Both sides prebuild unicode-xid with LLVM. The device candidate uses
the prior GPU6 materialization policy with `RUSTC_GPU_BACKEND=llvm`
to keep the dependency's inline methods externally callable. The host
enumerates declarations from that dependency's metadata once, including
monomorphic scalar signatures, trait and impl IDs and mangled names.
The worker matches the resolved trait item and receiver against those
declarations and emits AArch64 call relocations. No per-call CPU lookup
is needed. The test compares readelf relocations with the independent
declaration inventory and rejects the same input without those imports.
This policy differs from the pristine dependency's inlining policy.

The independent stock comparison uses the pre-adjustment expression type
where THIR shows a shared borrow. It records that missing adjustment
separately. For example, the `first_char` receiver of `is_ascii` in
`scan_escape` has type char but requires a shared reference at the call.
This is one reason the partial type counts cannot certify typing.
The `generic.rs` window fixture remains unsupported. A separate invalid
`select::<u64>` call with u32 arguments ensures the implementation rejects
explicit generic path arguments before inferring substitutions.

Both analysis recipes exercise the same ownership checks. The worker
treats fieldless enums as non-Copy. A by-value argument or binding moves
its input. Direct variant and wildcard tests inspect the discriminant
of an initialized binding. Both arms start with the state after the
condition, and a move in either arm prevents a later read. The stock
and device callers run [transfers.rs](transfers.rs) for both tags and
branch choices using the same tag adapter convention as Mode.

The negative cases in [run.py](run.py) compare E0382 with worker
error 13 and require no object. Each arm of a use after a prior move
is checked alone. With both uses present, stock points to the second
arm and the worker stops at the first. The runner records and checks
both spans. Enum reads in closures are conservatively unsupported
(error 12). The capture case tests that rejection against a later
stock E0382. This subset has no general capture analysis, Copy trait
selection, enum destructors or projected moves.

The compiler models a restricted subset of Rust. It uses its own typed
instructions and control edges, with no serialization into rustc's THIR
or MIR formats. It does not implement full trait solving, lifetime
constraints, general drops, aggregate layouts, arbitrary attributes,
privacy, lints, coherence, unwinding, local symbol mangling, CTFE
allocation closure, or metadata encoding. The emitter assumes a trusted
tester and a fixed Linux AArch64 target. Limits are 256 bodies and
imported declarations per image, 383 operations, eight argument registers,
64 simultaneous bindings, 28 expression levels and 31 fieldless enum
variants. The checks are sufficient for the tested fragments only.

## GX10 screen

Run `runs/resident-analysis-dru3uf88` on 2026-12-21 UTC used the
development fork, pristine stage1 and CUDA `sm_121`. It ran the Python
command in the recipe. A separate `just query-input` regression passed
in `runs/query-input-llskzdz3`. The driver's shared diagnostic prefix
still reads QIN1 in both modes. The worker checks the actual QIN2 wire
magic. The 659,099-byte full input had SHA-256
`02aa69f67e4b5c1bf9d007eff7d65dd356287db252306db752469706feefb32b`.

| Input | Stock object ms | CPU total ms | GPU total ms | Warm CPU µs | Warm GPU µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Full lexer, candidate rejected | 216.625 | 55.534 | 574.371 | 1213.752 | 545.468 |
| Whitespace | 19.709 | 31.269 | 571.779 | 7.072 | 96.992 |
| Mode | 21.358 | 28.985 | 570.860 | 16.464 | 147.119 |
| Identifier | 25.326 | 27.018 | 550.715 | 13.984 | 180.063 |
| Scalar | 21.723 | 24.351 | 533.732 | 13.695 | 203.311 |

Totals are single source-to-object process observations including cold
worker startup, host packing, transfer and publication, excluding the
consumer, dependency builds and subsequent diagnostics. The unchanged
full lexer row ends at rejection for CPU and CUDA. Warm times are medians
of five iterations after one warm-up, starting at the prepared input
and ending at host-visible output. These omit allocation and file I/O.
GPU setup alone in the separate scalar diagnostic cost 357 ms. Every
successful device run missed its CPU and stock times. These short
measurements support no performance recommendation.

The lexer has 74 bodies in 67 inference roots. The CUDA root intervals
overlapped for all 67, including quick rejections. This measures interval
overlap only. Eight roots passed the implemented checks, comprising
`EOF_CHAR`, `is_ascii`, the three Mode methods and three character
classifiers. There were 44 unsupported owners, 11 unsupported signatures,
three owners with explicit generic arguments and one unsupported type.
The first unresolved root in body order was `Cursor::new`, definition 12
at node 2482. The compiler lacks its lifetime-parameterized impl,
borrowed string input, aggregate result and iterator machinery. Primitive
propagation matched 291 of 2,159 stock expression scopes across 32 owners
before adjustments. The CPU profile recorded 22 external generic queries,
two dependency fn signatures and one external type query. The full
provider trace includes the symbol, predicate and environment queries
needed to name the two imports. No local body type checking, MIR or
borrow checking provider ran in this trace.

Both candidate schedules agreed on all nine subjects, including
rejections. The stock and native consumers produced identical output and
identifier files. The two mutable loans in the overlap case conflict at
source bytes 76 through 81 in both compilers. The unrestricted lexer
and the generic control still lack an independently importable candidate
rlib. The missing providers preclude a metadata timing or complete
stock loan, CFG, mono-item and diagnostic comparison.
