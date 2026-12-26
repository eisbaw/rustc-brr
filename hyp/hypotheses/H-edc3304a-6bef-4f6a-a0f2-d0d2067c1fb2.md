---
id: H-edc3304a-6bef-4f6a-a0f2-d0d2067c1fb2
title: Without huge pages in mold, full builds and builds after an edit are not slower, so rustc-brr can switch them off everywhere
tags:
- link
- huge-pages
- rustc-brr
archived: false
created_at: 2026-12-26T06:21:21.746248087+00:00
updated_at: 2026-12-26T06:21:21.746267909+00:00
kind: hypothesis
scope: GX10, idle GPU, fragmented memory; rustc-brr and tuned with and without MIMALLOC_ALLOW_THP=0; clean, body, iface and top in ripgrep, rust-analyzer, ruff and uv; medians of 6 rounds in turns
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
In test builds of uv, MIMALLOC_ALLOW_THP=0 cut the time from 12.3 to 3.7 s (series turns-2-uv), because up to 25 linkers at once asked the kernel for blocks of 2 MB that did not exist. A single linker on a machine with free blocks could profit from huge pages: fewer page faults for several GB of buffers. So the setting must be measured where only one program is linked. The same setting must be tried with tuned, or the comparison is not fair.