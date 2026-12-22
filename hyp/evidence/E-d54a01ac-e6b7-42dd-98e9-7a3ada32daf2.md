---
id: E-d54a01ac-e6b7-42dd-98e9-7a3ada32daf2
title: Concurrent GPU kernels overlapped but eight builds missed the CPU control
tags: []
data:
- D-24f967cb-66f7-4793-86f8-d2430589c26a
archived: false
created_at: 2026-12-22T11:42:15.473695902+00:00
updated_at: 2026-12-22T11:42:15.473706509+00:00
kind: evidence
source: GX10 stage1 release, first graph-parallel screen graph-resident-azpay_1j
locator: runs/graph-resident-azpay_1j-proof.tgz
observed_at: 2026-12-22T11:42:15.431418554+00:00
---
Eight fresh release targets, common CPU affinity 0–7, one Cargo job each, 3 randomized groups after warmup. Makespan medians in ms stock 747.124, CPU4 620.692, CUDA1 646.498, CUDA4 624.578, grouped CUDA4 644.955. True distinct-target overlap was 14.963 ms out of 128.903 ms union with 3 kernels at peak and none in the serial control. The grouped trace launched blocks for 3, 1, 2 and 2 clients. Only 6/24 requests shared a grid during timing. One and four targets lost to both CPU controls. This first run measures additive cold cost, changes only the scalar in its control and retains raw logs and per-launch trace records. The next run strengthens cold timings and distinct Unicode inputs.