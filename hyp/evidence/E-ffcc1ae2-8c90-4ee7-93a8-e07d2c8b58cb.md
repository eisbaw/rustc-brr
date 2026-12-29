---
id: E-ffcc1ae2-8c90-4ee7-93a8-e07d2c8b58cb
title: 0.5% fewer instructions in a full build of uv, as in ruff
tags: []
archived: false
created_at: 2026-12-28T19:01:21.195829384+00:00
updated_at: 2026-12-28T19:01:21.195887112+00:00
kind: evidence
source: 'prof/count-full.sh: perf stat over all rustc processes of full builds, laptop, 2026-12-28'
locator: ''
observed_at: 2026-12-28T19:01:20.892901437+00:00
---
uv 1676.8 to 1668.6 billion instructions (-0.49%). ruff: -0.45%. Instructions of a version repeat to 0.05%. Cycles repeat to 1.5% in ruff; in uv other builds ran at the same time during the first versions, so its cycles are not used. The criterion asks for processor time on gx10; the series there only compares all changes together with the version before.