---
id: E-ee3cc8ab-99f0-4ade-ad53-0db99c9a7837
title: Two streams missed the 5% wide Cargo target despite shorter burst queues
tags: []
data:
- D-b32fa444-9a04-4160-b91b-a6807b51b9d9
- D-37ca9564-42f1-43ab-8e6d-4775038bd788
archived: false
created_at: 2026-12-20T22:53:41.036902800+00:00
updated_at: 2026-12-20T22:53:41.036916289+00:00
kind: evidence
source: gx10:~/topics/rust_gpu_accel/runs/unit-streams-yhppifcu and runs/stream-queue-7cmv9kgd
locator: ''
observed_at: 2026-12-20T22:53:41.020035939+00:00
---
Warm single, streams, batch(2,500 µs) startup ms 209.85, 219.97, 213.62. Device buffers bytes 138312496, 276624992, 42514016 + peak scratch 13476. Pinned stream slot 20971552 bytes. VmHWM KiB 122528, 143104, 142992. Ten balanced trials per graph after warmup. Clean release Cargo medians ms wide 179.04/180.77/180.54, gated 247.47/237.44/243.08, classify 1329.71/1331.15/1316.41. Paired single over streams medians (95% bootstrap, 10000 resamples using Random(520023) per package) wide 0.992 [0.940,1.027], gated 1.006 [0.983,1.103], classify 1.015 [0.973,1.035]. Wide selected submissions per Cargo second 22.34/22.13/22.16. Accept-to-dispatch wide 10/9/299 µs includes read and validation. Separate synchronized 8-client burst medians after one excluded warmup, 80 requests each. Client start to accept including connect and scheduling 483.5/312.5/315.5 µs, round trip 580/421.5/418.5 µs. Dependencies still permit Cargo metadata pipelining. Short device traces cannot establish frequency of overlap across trials.