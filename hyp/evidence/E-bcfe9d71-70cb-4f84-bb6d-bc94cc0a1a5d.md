---
id: E-bcfe9d71-70cb-4f84-bb6d-bc94cc0a1a5d
title: Rejected comparison on memory pressure
tags: []
data:
- D-b57e241c-97ed-4799-88ea-9a7c924b7077
archived: false
created_at: 2026-12-22T16:34:55.801018733+00:00
updated_at: 2026-12-22T16:34:55.801027791+00:00
kind: evidence
source: Nix just graph-activity on GX10. Runs stock-critical-ulc3asi0 and graph-resident-qpud9k3m. CUDA and cargo receipts, CPU stage timeline and crox for compiler.
locator: runs/pressure184.tar.zst
observed_at: 2026-12-22T16:34:55.760236769+00:00
---
The first measured eight-target stock sample had a 10,151 us full PSI increase above the 10,000 us ceiling. Both profile and product data retained for diagnosis. Exclude from paired wall estimates. The driver maintained the existing pressure rule and exited with an error on evidence replay.