---
id: TASK-195
title: Compact GPU owner staging and measure the critical path across builds
status: Done
assignee: []
created_date: '2026-12-22T23:54:00Z'
updated_date: '2026-12-23T00:02:00Z'
labels:
  - research
  - native
  - parallel
dependencies: []
priority: high
ordinal: 198000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
E-5dee7f37 clears 10,782,936 bytes of lexer scratch in every graph including one Body record per possible token. Test compact owner staging in candidates/graph-owners, preserving stable declaration order, parallel launches and the source-only contract.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Compare compiler memory and initialization costs for one and eight four-crate builds on GX10. Require bit-identical products, independent source edits and an overflow rejection with a valid sibling.
- [x] #2 Measure paired publication latency against graph-mapped, including matched CPU, cold start and separate Cargo results. Report evidence even on rejection.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
c36301b5 H-1f9c261c E-a8cae87e. GX10 just graph-owners. Device scratch fell 5,744,320 bytes per slot. Warm reset medians 29.76 to 11.95 microseconds single, 51.94 to 19.71 eight. Paired elapsed ratios 0.972 single, 0.894 eight, five of six eight wins. Separate matched CPU/GPU warm 0.967/1.346 ms and 1.136/2.555 ms. All 64 stock checks replayed with QEMU. Both targets rejected 257 owners and published the valid sibling. Separate cold, Cargo and trace overlap limits in Hyp. First two traces rejected before introducing explicit CUDA graph dependency checks for the same-stream linker and output. Does not establish Cargo, speed parity or general Rust coverage.
<!-- SECTION:NOTES:END -->
