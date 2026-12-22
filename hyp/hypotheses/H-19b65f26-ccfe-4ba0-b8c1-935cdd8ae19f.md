---
id: H-19b65f26-ccfe-4ba0-b8c1-935cdd8ae19f
title: CUDA HIR caller-bound matching improves release build latency against stock and the same CPU solver
tags: []
archived: false
created_at: 2026-12-22T20:13:39.853530034+00:00
updated_at: 2026-12-22T20:13:39.853537433+00:00
kind: hypothesis
scope: TASK-067 GX10 8-job Cargo workspace, hir-bounds persistent primary HIR and secondary joint GPU path.
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
Six orders, two CPU controls, fresh targets each time. Exclude initial diagnostics. Include startup separately. Compare against previous 10x reduction goal.