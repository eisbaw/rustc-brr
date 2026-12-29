---
id: A-c1afbb63-b64c-47af-b52f-bdd0ef04f394
title: 'Assessment: falsified'
tags: []
archived: false
created_at: 2026-12-29T22:57:10.310890877+00:00
updated_at: 2026-12-29T22:57:10.312100911+00:00
kind: assessment
hypothesis: H-cf7a6467-9bce-4fec-baad-b4a5ea8ab20e
judgment: falsified
confidence: 0.8
evidence:
- E-6b60f3bc-4ea2-4d7b-9d5b-402c629e6c22
criterion: F-7729138a-3ed3-45d0-9a81-2d5fe5fe2d3a
based_on: eb305b0da7b5d86dc97696df0c082ea78ca30ad389ee6babbf73a2f8ce4203e7
supersedes: []
---
3% less processor time in rust-analyzer and ruff, but no certain gain in time: 1.3% more and 1.6% less in the medians. The function stays in, as it never costs time in the medians beyond noise and saves processor time.