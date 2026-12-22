# Native AArch64 emission for first_token

On GX10, run `nix-shell --run 'just lexer-token'` after preparing the
[pinned toolchains](../lexer-mir/README.md). The input is the complete
QIN5 image of `rustc_lexer` 0.1.0 produced by CPU rustc after parsing,
resolution, type checking and capture inference. The worker takes no
local THIR, MIR, borrow-check results or machine code as input. The
[driver](run.py) separately queries stock rustc to inventory the graph
and build the reference programs.

## What stays on the GPU

Each sample uploads one image. [Lowering](../lexer-mir/) constructs
indexed instructions for all 74 bodies. The [parallel scheduler](../lexer-parallel/)
traces their control flow and collects local calls, loans and binding uses.
One lane [walks the dependencies](graph.cuh) from `first_token`. The
unchanged input reaches 27 functions, including both constructors and
the cursor methods. The literal initializer of `EOF_CHAR` supplies the
ordinary value and three pattern comparisons.

[Instruction selection](select.cuh) assigns a lane to each instruction
slot, skipping unreachable code. The backend specializes the observed
core operations, including UTF-8 iteration, on the pinned identities
and operand shapes. One 256-thread block per requested body validates
edges and [scans fragment sizes](../lexer-parallel/layout.cuh). One lane
[builds the ELF tables](object.cuh), then parallel encoding fixes local
calls and branches. A single fixed-capacity readback returns status,
body IDs and the relocatable object. The g++ control runs the same
algorithm on the CPU with serial loops and scans.

## Calling convention

The generated program runs on AArch64. Its C entry
`gpu_first_token(ptr, len, out)` expects a nonempty valid UTF-8 slice
and space for seven aligned `u64` words. The result holds the TokenKind
ordinal, nested literal ordinal or flag, three literal fields, suffix
offset and byte length. Unused payload fields are zero. Local functions
use a private convention with arguments and results in x0–x6. Each dense
HIR local gets 56 bytes of stack. Cursor stores the original byte count
and the current and end pointers of its mutable Chars iterator.

Two `R_AARCH64_CALL26` relocations target `gpu_xid_start` and
`gpu_xid_continue`. The [caller](caller.rs) supplies these C wrappers
around stock-compiled `unicode-xid` 0.2.6. They run when the linked
program executes. There are no host callbacks during GPU compilation.

## Controls and scope

`worker input.qin output.o [repeats] [--all|--missing]` requires a
fresh destination. Rejection exits 1 with diagnostics and no object.
`--missing` hides `advance_token` (404), and `--all` requests the whole
library and encounters an unsupported nested body (95). The driver also
checks the site of a conflicting mutable loan (499), rejects changed
core and unicode-xid identities, and compares CPU and GPU objects byte
for byte. It checks all seven fields against stock on 71 inputs spanning
35 token kinds and eight literal kinds. Changing the sentinel to slash
and independently reverting one value or pattern use tests the effect
of each on linked behavior. Entry traps check execution of four local
functions and both external wrappers.

Only the trusted pinned images and tested source changes are in scope.
Layouts assume the observed declaration order and scalar widths.
Panic paths trap without reporting or unwinding. The inherited lexical
checks for explicit loans and repeated moves cannot establish general
borrow safety or handle arbitrary lifetimes and drops. The backend
inherits the [packed graph limits](../lexer-parallel/README.md) and
requires stack frames below 64 KiB, at most 48 instructions per fragment
and an ELF object within 128 KiB.

Warm worker samples include transfers and arena clearing. Projection,
startup, linking and program execution are separate costs. This experiment
emits a private object for one reachable graph. It produces no Rust crate
metadata or archive and cannot establish a Cargo build speedup.
