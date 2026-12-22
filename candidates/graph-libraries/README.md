# Two native source libraries in one Cargo build

Run `nix-shell --run 'just graph-libraries'` on GX10 after preparing
the [pinned compilers](../crate-batch/README.md#measurement) and
[frozen offline workspace](../../benchmarks/README.md). The optional
`--smoke` argument skips the timing, edit and projection comparisons.
The command prints the trial directory under `runs/`.

The wrapper dispatches Cargo's two ready dependency invocations directly
to the fork. Both share a two-slot native worker. SRC4 compiles the original
Unicode files and a [bounded slice template](../source-unicode/README.md).
SRC5 accepts one unsigned public literal and produces a typed constant
record. CPU rustc still produces the Rust metadata and archives. The
pristine compiler builds the downstream lexer and binary. Neither dependency
requires a preliminary Cargo build or a stored application identity.

The diagnostic lexer projections read the same current-target Unicode
metadata selected by Cargo. The checks compare its hash and stable crate ID
with the stock metadata reader and match both method symbols to the actual
lexer imports. Stock Unicode has inline methods. The generated definitions
materialize those methods, moving the call boundary. The separate constant
client uses the dependency in an array length. The two edit trials change
the bias and the classification of a combining mark in a local path graph.

Every timed pair starts a new service and uses two empty targets. Cold time
starts at service launch, persistent time at the second Cargo invocation.
Both end when Cargo exits. Stock uses two ordinary Cargo invocations. The
first group warms the system. The three remaining groups are an exploratory
screen. Check `timeline.json` for actual overlap. Worker slot assignment
alone cannot establish concurrent kernel execution.
