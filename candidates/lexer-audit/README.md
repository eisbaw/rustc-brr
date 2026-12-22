# Auditing resident compilation

On GX10 use the prepared compiler pair and four completed runs, in this order.

1. `just lexer-loans-alignment` for loan masks and issue records.
2. `just lexer-instances` for combined CUDA library and generic packets.
3. `just lexer-wide` for distinct standalone inputs, errors and objects.
4. `just lexer-replay` in its own [clean checkout](../lexer-replay/) for the actual Cargo receipts.

Pass the four output directories to the audit from the GX10 research checkout.

```sh
nix-shell --run 'just lexer-native-audit "$LOANS" "$INSTANCES" "$WIDE" "$REPLAY"'
```

The audit checks compiler pins and input digests before replay. It rebuilds
the diagnostic workers from current source. Compute Sanitizer checks
memcheck, racecheck and synccheck independently. Do not compare instrumented
execution times with normal runs.

Each mixed batch contains an accepted input, an E0499 case, a different
accepted input and a deliberately changed unicode-xid identity. The two
valid outputs must reproduce the archived individual objects and neither
failure may emit an object. Both policies run CPU serial and multicore,
GPU serial, streams and grouped schedules, then instrument the grouped
launch. The checks also compare the combined generic packets and the
typed observer's active loan masks. Bit numbering can change between
schedules, so the observer compares decoded records. These checks cover
the pinned inputs and do not establish original MIR or loan identity.

The Cargo checks run separately without executing the archived binaries.
They can also be run locally on the unpacked replay archive with
`python3 -B candidates/lexer-audit/replay.py "$REPLAY"`.

For the local evidence store, use `hyp check` and
`hyp export --format json --output runs/audit-current.json`. Then run
`nix-shell --run 'just research-audit runs/audit-current.json'`.
This checks the asset digests and sizes, evidence and assessment references,
task dependency graph, Hyp identifiers and local links in the root Markdown
files and immediate candidate documentation. The command expects the
project's existing Backlog front matter format and a current Hyp export.
