---
id: E-c7c61fff-573f-4c9f-87e0-476dfaab9b2a
title: Independent metadata probes, sanitizer replays and a corrupted cleanup edge
tags: []
data:
- D-3ae35c9a-7cc6-4c91-bab2-436f4756ac8e
archived: false
created_at: 2026-12-22T01:48:08.155879833+00:00
updated_at: 2026-12-22T01:48:08.155888290+00:00
kind: evidence
source: gx10:topics/rust_gpu_accel/runs/{audit-lexer-f97on5sz,audit-imports-le7cf4_g,lexer-mir-dq1vcb2q}. Nix python3 -Bu runs/native-audit92.py runs/lexer-native-yf43p7c0, just whole-worker after stale refusal, python3 -Bu runs/import-audit92.py and just lexer-mir. Scripts, diagnostics and compact results in archive.
locator: runs/audit92.tgz
observed_at: 2026-12-22T01:48:08.132567782+00:00
---
Native worker and input digests matched E-d3614b8a. Two repetitions each under memcheck, synccheck and racecheck produced the same 13,085 byte object without reported errors or shared hazards. CPU and CUDA reject truncated final table and preexisting destination. Four guard faults reject host THIR, MIR, borrowck and missing capture. Stale whole worker e6f7167f refused against 1cf0486c. Rebuilding restored GPU6 and GPU7. Independent stock consumers each diagnosed E0514 naming the respective default-ABI archive. Matched ABI fresh GPU libraries ran, yielding true for Ω and Ident 3 for Ω0. Same 74-body CPU/CUDA graph digest without timestamps, 646 control comparisons per MIR stage. Six corruptions detected including redirection of cleanup PC 22421 to normal return 22420 at call site 122. Trusted paired compiler products and small execution probes only. No claim of arbitrary malformed input handling, general regions or destructor correctness. The earlier cut remains limited to nine native functions and no stock metadata.