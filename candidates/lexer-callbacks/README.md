# Native escape routines and shebang handling

Run `nix-shell --run 'just lexer-callbacks'` on GX10 after preparing
the [paired compiler and registry](../typed-declarations/). The
[driver](run.py) projects the entire pinned rustc_lexer module with
host resolution and type checking. It compares all lowered bodies to
stock THIR, built MIR and drop-elaborated MIR in a separate replay.
The timed CUDA and single-thread C++ workers use the same source.
Warm samples start at the typed image and end at a host-visible
object buffer. They exclude projection, setup, file writes and linking.

[Scheduling](schedule.cuh) starts from seven public functions. The
device follows calls, nested closures and the function items used in
Result::map. It selects 17 handwritten functions and six closures.
A single AArch64 object contains all 23. The two mutable adapters
reference the outer callback through a borrowed environment and
use PC-relative addresses for the generated closure bodies.

[Selection](select.cuh) specializes the pinned core and std calls.
This includes char iteration, ASCII prefix and newline matching, range
indexing, UTF-8 widths, result combinators and callback dispatch. Only
trusted paired QIN5 products and this call vocabulary are supported.
Search for a char requires ASCII. Prefix literals are limited to eight
unescaped ASCII bytes. Panic and invalid indexing trap in this abort
profile. The owner checks include a direct mutable overlap rejection.
They do not implement general lifetime inference.

The [client](client.rs) links independently against pristine Rust and
each worker's object. The object has no undefined symbols. It receives
the caller's closure as a synchronous environment pointer and function
pointer. The client supplies two monomorphized trampolines at runtime,
one collecting ordered events and one folding a checksum. The workers
invoke no CPU callback during compilation. The change to byte-string
ranges must affect just that callback and preserve the event boundaries
between inputs. Separate copies of the original executable must reach
each patched entry. This private ABI does not publish generic MIR,
provide Rust metadata or establish whole-crate speedup.
