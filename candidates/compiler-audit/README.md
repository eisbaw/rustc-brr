# Checking native executable and loan evidence

Run with the paired compiler workspace and the original experiment outputs.
The first command reads saved files only. The second runs the retained
workers on GX10. Use trusted, local experiment directories. The GPU check
uses the recorded command and toolchain paths for a fresh typed projection.

```sh
nix-shell --run 'just compiler-audit runs/compiler-program-slcz1tnp runs/lexer-places-re7p2dec runs/compiler-program-4it9leq0'
nix-shell --run 'just compiler-device-audit runs/compiler-program-slcz1tnp runs/lexer-places-re7p2dec runs/replay-d3f484355a/runs/compiler-program-4it9leq0'
```

For offline replay from the Hyp captures extract the program, aligned place
and clean Cargo archives into their respective directories. Extract
`real127.tgz` from the audit evidence into the program directory as well.
It contains the measured archives, metadata and linked products. The
instrumented runs require the original GX10 directory layout, including
the prebuilt workers, registry and dependencies.

* [Artifact verification](proof.py) checks the three recorded link paths,
  symbol inventories, allocation and call relocations, unwind records,
  cleanup control flow, retained archive inputs and negative outcomes.
  A symbol swap is checked against the retained inventory. A function
  that LLVM optimized away has no separate linked address to validate.
* [Location verification](points.py) replays the normalized stock comparison,
  rejects an out-of-range mask bit and exchanges two same-size live sets
  at actual calls. It does not infer general region equivalence.
* [Cargo replay](replay.py) checks the clean revision, trial groups, fresh
  flags, leaf and library edits, negative controls, object hashes and
  physical work. Its zero-worker calculation holds the schedule fixed.
  It subtracts the library's accepted-to-finished interval and the consumer's
  sent-to-complete interval. The remaining gap is measured against half
  of each paired pristine trial.
* [Device replay](device.py) alternates library and program requests
  on the same slot. A standalone dependency mismatch is rejected before
  borrow checking. Reprojecting the edit with the locked dependency
  exercises the actual borrow error. A truncated GPU7 frame fails at the
  client before dispatch. Later outputs must still match. Three separate
  place replays per sanitizer compare the event tables to CPU records.
  Instrumented durations are excluded from performance results.
