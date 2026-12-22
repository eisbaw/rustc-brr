# Parallel native object planning

On a prepared GX10 release checkout, run `nix-shell --run 'just parallel-object'`.
The recipe checks the pinned sources, verifies both compilers and rebuilds
the [shared worker](../resident-analysis/worker.cu) for each input policy.
It prints the fresh run directory. To profile one worker separately, set
`run` to that directory, then run

```sh
"$run/resolved" parallel "$run/192/resolved.qin" "$run/new.facts" "$run/new.o"
```

Omit the facts path for one-shot compilation. Select `cpu` for the indexed
host control or `gpu` for the original one-lane planner. All three execute
the same HIR analysis. Resolved inputs retain expansion and resolution on
the CPU. Typed inputs also retain host type checking.

## Device schedule

[Layout](layout.cuh) runs between loan checks and encoding. One 256-thread
block covers the existing limit of 256 bodies and 256 imported declarations.
Each body lane reduces its conflicts, validates its MIR and compares the
interned short name against earlier native definitions. Duplicate detection
still uses quadratic total work. The minimum duplicate index wins only if
all analysis succeeded. Invalid outputs have size zero.

A CUB block scan assigns disjoint text, symbol, string and relocation ranges.
Per-import minima over ordered call sites determine symbol ranks. Strings
follow declaration order even when call order is reversed. Thread zero
writes fixed headers, section names and alignment padding. Section sizes
are device-local. Encoding and the final mapped publication stay in the
same stream. The worker synchronizes once per compilation after publication.

## Reading the evidence

`results.json` holds input and artifact hashes, checked facts, refusal details,
shuffled process order and raw microsecond samples. Every process with
diagnostics runs one warmup, five timed compilations and one instrumented
replay before diagnostic downloads. A separate cold process includes setup,
object writing and exit. `pack_us` is the fork process wall time through QIN
writing, including `prepare_us`. `stock_us` is pristine rustc object emission.
At 192 bodies the reported ratios pair process medians within each of three
blocks. The stock and packing measurements are single observations per
fixture and policy. Measure cold latency as packing plus cold worker time.

The scaling fixtures use one codegen unit, Rust ABI, v0 mangling and
`-Zcross-crate-inline-threshold=never` to keep exported functions callable.
The harness checks every link name, executes six input pairs per function
and compares with a pristine caller. Generated and duplicate inputs use
the stock sysroot with the pinned upstream ABI switch. Imported cases use
each compiler's own sysroot. Before timing those cases, both compilers
build unicode-xid 0.2.6 through LLVM. The fork uses its whole-crate instance
policy to force the two inline methods into the archive. Checks include
both relocation orders and all Unicode scalar values. The full lexer
must still fail without an object, as must a pair of legal module-qualified
functions whose short names collide. These are isolated object tests.
Metadata, ordinary library imports and Cargo performance remain unmeasured.

## Negative replay

After a run, export `run` and use this replay from the repository root.
It moves the second declaration's diagnostic to byte zero in an isolated
copy. The original must pass, and the changed diagnostic must fail even
though the error code and number of rejected roots are unchanged.

```sh
PYTHONPATH=candidates/parallel-object python3 -B - "$run" <<'PY'
from pathlib import Path
import shutil
import sys
import tempfile
from run import diagnostics

with tempfile.TemporaryDirectory() as tmp:
    folder = shutil.copytree(Path(sys.argv[1]) / "duplicate", Path(tmp) / "duplicate")
    args = (folder, "resolved-parallel", 2, "resolved", "parallel")
    diagnostics(*args)
    log = folder / "resolved-parallel.out"
    log.write_text(log.read_text().replace(" Item/ lo=50 ", " Item/ lo=0 "))
    try:
        diagnostics(*args)
    except RuntimeError as error:
        print("Rejected changed range", error)
    else:
        raise RuntimeError("missed changed duplicate diagnostic")
PY
```
