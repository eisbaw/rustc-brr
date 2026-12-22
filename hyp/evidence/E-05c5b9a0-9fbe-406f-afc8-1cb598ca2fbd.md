---
id: E-05c5b9a0-9fbe-406f-afc8-1cb598ca2fbd
title: Private rustc validates all 35 original runtime bodies, their 53 allocations and EOF
tags: []
data:
- D-46bb4900-5143-4223-8083-3a5385bef37c
archived: false
created_at: 2026-12-22T08:37:30.325310142+00:00
updated_at: 2026-12-22T08:37:30.325317283+00:00
kind: evidence
source: GX10 just candidate lexer-intern release 13e47b8dd, run lexer-runtime-mir-cp6hcod1 c069ae5026. Includes original and edited source, QIN projections, GPU and CPU results, stock dumps, session commands and diagnostics. Built tools and libraries excluded.
locator: runs/lexer-runtime-mir-cp6hcod1-proof.tgz
observed_at: 2026-12-22T08:37:30.295153392+00:00
---
Fresh GPU and CPU exports agreed. Original and edited with resolved and typed entry gave four sessions with three repetitions each, all 35 bodies and scalar 9 under -Zvalidate-mir and active host provider guards. Independent input comparison to pristine MIR and imported identities covered 227 stock outcomes, 330 device edges, 1305 blocks, 1071 source locals and 145 calls. Only body 66 changed. Both projections rejected parent swap, literal edit, removed unwind, crossed source reply and forced host typeck and MIR. Original medians typed/resolved in ms for worker GPU 3.614/6.633, CPU 1.639/1.831, interning 1.593/1.703, validation 2.429/2.459 and whole private host process 38.70/42.77. A separate LPB1 metadata-only control with host forwarders took 34.30/45.39 ms including 3.60/6.15 ms metadata. Runtime(Initial) private MIR was never exposed as optimized MIR, emitted or executed. Stock checks constrain LRM1 input rather than downstream behavior of rustc objects. Limited allocation model, no debug scopes or generic destructor coverage.