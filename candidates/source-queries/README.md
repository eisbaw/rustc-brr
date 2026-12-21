# Crate-wide Rust constants on the GPU

The [native source compiler](../whole-source/README.md) now supports
private unsigned constants and indexed lookup across a single Rust
file. This extends SRC1 and the [SRC2 library path](../source-rlib/README.md).
The [index](index.hpp) assigns stable function and constant IDs in separate
ranges. It checks full identifiers in each hash bucket. Function and
constant declarations share a value namespace, including forward references.
An invocation still targets a dense function ID. Constants have no ELF symbol.

[Constant evaluation](eval.hpp) parses a postorder expression per declaration.
A single CUDA block works through many declarations concurrently. Lanes
resume at the first unresolved read after each publication barrier. A round
with pending queries and no completed query rejects a dependency cycle.
The final answers become typed literal nodes in function bodies. The same
device allocation holds constant scratch and later body trees. Shared
implementation headers give the flat CPU schedule the same pass order.

The restricted grammar accepts private u32, u64 and usize constants,
decimal literals, other constants, parentheses and the binary operators
`+ - * & | ^`. Reject unsupported syntax, unsigned overflow, type conflicts,
duplicate names and bindings that would shadow constants. Bounds include
2,048 functions, 2,048 constants and 4,096 combined fn, const and pub marks.
The existing source, expression, memory and object size limits still apply.
The direct SRC1 wrapper currently reports an unknown diagnostic for cycle
code 13. SRC2 reports the numeric code.

## Reproduce the screen

Use [the release pair](../crate-batch/README.md#measurement) and the existing
GX10 Nix shell with Nsight Systems. Stage new paths before local
`just sync pin-inputs`. Run `just source-queries` on GX10. For another sample
with unchanged verified worker binaries, run
`python3 candidates/source-queries/screen.py`. Use a quiet machine.

The [workload](workload.py) generates eight libraries, each containing
48 pipelines of 16 stages. All 6,144 functions and 6,144 constants are
reachable from an ordinary Rust consumer. A Python calculation supplies
expected output for four inputs. Stock and experimental builds use the
same source. The CPU and GPU workers must emit identical machine objects
and linked executables. The timed interval includes Cargo, the CPU rustc
metadata encoder, archives, CPU consumer compilation and native linking.
A separate CUDA trace checks uploads and kernel ordering.

The [GX10 results](../../hyp/evidence/E-034982e4-3de1-4a6c-bdee-891feb29d30b.md)
use fresh release targets, eight CPU cores and four worker slots.

| Configuration | Cold including teardown, once | Warm median of three |
| --- | ---: | ---: |
| Pristine rustc | 507 ms | 502 ms |
| Restricted compiler on CPU | 224 ms | 211 ms |
| Restricted compiler on GPU | 633 ms | 212 ms |

The median paired warm gain was 2.34× over pristine and 0.998× against
the same compiler on CPU. The generated program was 2.70 MB against
0.77 MB stock. Execution including process launch took 0.60 ms against
0.40 ms. The synthetic workload, limited language coverage and different
optimization policies restrict the comparison to this experiment.
