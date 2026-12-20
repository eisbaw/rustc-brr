---
id: P-26fd8e8e-6c34-4bcb-982e-d9a4dda3b38c
title: Median paired CPU/GPU wall ratio exceeds 1 with all blocks correct
tags: []
archived: false
created_at: 2026-12-20T22:55:02.662140493+00:00
updated_at: 2026-12-20T22:55:02.662144430+00:00
kind: prediction
hypothesis: H-48af167c-9cb3-45ef-bb21-79990c246d6c
conditions: 20 alternating trials after a warmup. Include GPU packing, upload, compute, download and remapping. Exclude parsing, CUDA startup and correctness checks on both sides.
---
