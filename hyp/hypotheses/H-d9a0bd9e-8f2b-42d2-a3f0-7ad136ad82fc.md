---
id: H-d9a0bd9e-8f2b-42d2-a3f0-7ad136ad82fc
title: 'With code generation beside the metadata, collecting functions early pays off again: without it, builds after an edit inside a function take at least 3% more time in rust-analyzer'
tags:
- parallel
- ' edit-loop'
archived: false
created_at: 2026-12-25T15:14:25.506190691+00:00
updated_at: 2026-12-25T15:14:25.506210826+00:00
kind: hypothesis
scope: GX10, idle GPU, our optimized compiler with Cranelift and complete units (ours+all+best+complete+clif+path); medians of rounds in which the setups take turns; -Zcodegen-beside-metadata on, with and without -Zearly-collection, 8 rounds
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
Without that flag, early collection cost 2% (H-1faa770c), because code generation waited for the metadata anyway. Now it waits for the lints and for the list of functions, so the list is on the longest path.