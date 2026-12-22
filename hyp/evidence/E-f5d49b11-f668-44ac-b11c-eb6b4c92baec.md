---
id: E-f5d49b11-f668-44ac-b11c-eb6b4c92baec
title: Initial CPU ranking and failed attempts to interpret preloaded compiler profiles
tags: []
data:
- D-9a681176-5188-41a9-bef7-6be9c187258b
archived: false
created_at: 2026-12-22T16:32:56.248179998+00:00
updated_at: 2026-12-22T16:32:56.248190171+00:00
kind: evidence
source: GX10 stock-critical-ina95zuV, graph-resident-eph3ofxi and graph-resident-h84nstn8. Initial self profiles and flight checks preceding the integrated run. Driver 6bb3085fa11bf600eeebfff976ac14c36b0cb90e6b98a87e72bf94ccfc7e0d09 for successful pilot.
locator: runs/critical-pilots.tar.zst
observed_at: 2026-12-22T16:32:56.197115345+00:00
---
Initial stock CPU lexer had 86.107 ms LLVM in a 180 ms unit. Frontend critical-path model on generic 725.785 ms, derive-json 2000.071 ms. First driver failed to import an offline verifier absent in c7b844e03c. Next failed because rustc_driver children do not always emit process_name metadata. Each child was identified instead by its observed PID, exact per-crate mm_profdata path and same-PID CPU events. Separate proof replay must account for the nsys command enclosing the worker. Corrected pilot observed zero LLVM module events in all four units and Cargo exit 101 on both on-device errors. Single warm stock/CPU/GPU 323.587/134.634/140.008 ms and eight 512.226/184.409/190.861. Timing screen only. The result below uses the integrated repeat.