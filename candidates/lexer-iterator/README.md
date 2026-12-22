# Native iterator compilation

Run `nix-shell --run 'just lexer-iterator'` on GX10 after preparing the
[paired compilers](../typed-declarations/README.md) and syncing and
pinning the source. The [driver](run.py) builds two workers from the
same source. The CUDA worker uses a single typed upload and a terminal
result per compilation. The CPU worker runs the same passes sequentially.
The timed input is the full typed QIN5 image including host capture and
type inference. It excludes local MIR, code generation and loan answers.

The worker starts with `rustc_lexer::tokenize` in the published 0.1.0 crate.
It checks the [opaque type and closure](graph.cuh) and follows the move
capture, local calls and the sentinel constant. It uses the shared
[lexer backend](../lexer-token/) for the graph rooted at `first_token`.
The [iterator selector](select.cuh) handles construction, reads and writes
of the captured slice, indexing and optional tokens. Its UTF-8 check
allows the empty suffix and traps on an invalid boundary. The two
exported AArch64 entry points use a private C calling convention.

* `gpu_tokenize` accepts a pointer, a byte length and a writable two-word
  buffer. It writes the captured slice into the buffer.
* `gpu_iterator_next` receives the state and a writable seven-word token
  buffer. It returns 1 for a token and 0 for exhaustion. Token fields
  have the [same encoding as first_token](../lexer-token/README.md).
  The internal `gpu_first_token` symbol in this object uses the private
  register convention. Only the two iterator entries are for callers.

The [probe](caller.rs) alternates two instances and calls both twice
past exhaustion. Stock Rust provides the independent oracle and builds
both probes. Host code also compiles Unicode support and the two
foreign predicates. The changed closure stops when at most one byte
remains. It tests control flow independently of token payload decoding.
The driver checks all fields, the full stream and linked execution
traps. An [invalid caller](escape.rs) tests the stock opaque lifetime.
The worker separately rejects an invalid static bound in the library.

This is a fixed, trusted compiler profile with a specialized slice and
closure representation, lexical loan checks and abort-only panic paths.
The worker emits no Rust metadata. Repeated samples time one request
including transfers and arena clearing after the first sample. Arena
bytes exclude driver overhead and device stacks. The cold estimate
adds the fresh projection and worker process measurements. Stock library
time includes metadata. Client compilation, linking, execution and
setup of the Unicode dependency are reported separately. These
measurements cannot establish a Cargo speedup.
