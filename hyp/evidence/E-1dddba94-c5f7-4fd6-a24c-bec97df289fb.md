---
id: E-1dddba94-c5f7-4fd6-a24c-bec97df289fb
title: An earlier measurement bounds the gain at 0.7% of processor time in full builds of ruff
tags: []
archived: false
created_at: 2026-12-28T21:45:22.657543059+00:00
updated_at: 2026-12-28T21:45:22.657605352+00:00
kind: evidence
source: H-b140b2e2 (2026-12-28, stack samples, laptop), found only after this was filed
locator: ''
observed_at: 2026-12-28T21:45:22.327416644+00:00
---
Recording reads is 1.2% of the time of rustc in a whole build of ruff, as crates from crates.io have no graph, and about 60% of it is at the lock: at most 0.7%. In rust-analyzer the share of the workspace is larger, but the 1.6% of the profile are only for the phases before the early interface of one crate. Remembering the last reads instead of taking the lock (H-b140b2e2) made two crates 1% slower. So at least 1% is unlikely.