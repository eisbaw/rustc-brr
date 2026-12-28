---
id: H-da0d8e02-b3bc-4fc9-8a8b-1992e4bcae86
title: Built with BOLT and for the processor of the machine (atomic instructions without a helper function), our compiler needs at least 4% less processor time in full builds of all four projects
tags:
- clean
- compiler-build
- bolt
- instruction-cache
archived: false
created_at: 2026-12-28T09:13:46.340022742+00:00
updated_at: 2026-12-28T09:13:46.340055246+00:00
kind: hypothesis
scope: rustc-brr on GX10, scenario clean; same sources, with profile data in both
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
BOLT alone saved 2.4% and 2.7% on 2026-12-24 and was dropped because 3% had been predicted (H-7ea1200e). Atomic operations in every lock and Arc call a helper today, since the official build has to run on any 64-bit Arm (H-a2c68efa, never measured).