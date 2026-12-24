---
id: E-fa16221b-a8e6-43b2-87be-a9d0eabd0ae0
title: With an idle GPU, the body edit takes 3.35 s on all cores and 3.31 s on the fast ones.
tags: []
data:
- D-091348d9-0f2f-44b0-a83d-fadd4deb1b3e
archived: false
created_at: 2026-12-24T00:45:42.990128054+00:00
updated_at: 2026-12-24T00:45:42.990140759+00:00
kind: evidence
source: bench.py on gx10, 10 runs each
locator: ''
observed_at: 2026-12-24T00:45:42.877517443+00:00
---
Medians 3.35 (3.29-3.47) on all cores, 3.36 (3.22-3.46) with uclampset -m 1024, 3.31 (3.23-3.40) with taskset to the fast cores. The earlier difference between runs, up to a factor of 2, came from the GPU: while the vLLM server on the machine works, one rustc on one pinned fast core takes 371 instead of 252 ms.