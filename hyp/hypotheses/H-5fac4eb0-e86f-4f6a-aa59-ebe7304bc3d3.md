---
id: H-5fac4eb0-e86f-4f6a-aa59-ebe7304bc3d3
title: Mapped source and result copy kernels remove the late-start wave and cut eight-graph compile latency
tags: []
archived: false
created_at: 2026-12-22T23:48:44.828705407+00:00
updated_at: 2026-12-22T23:48:44.828713317+00:00
kind: hypothesis
scope: TASK-194 Original graph-ident against same CUDA graph with mapped host transfer kernels. Same lexer and dependency compiler objects, single context on GX10. One and eight restricted four-crate builds.
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
Copy the request and product exactly once on device using explicit kernels and graph dependencies. Compare untraced median elapsed ratios from six alternating pairs of twelve warm builds per width and independent CPU measurements. On separate Nsight traces measure the spread of warm ingress starts across eight clients and compare it with earliest egress. Report cold, byte and edit controls.