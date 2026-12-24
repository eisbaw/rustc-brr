---
id: H-edb2bab5-30dc-4cdb-bd41-e7a470c9cde5
title: Writing the metadata of a crate while its code is generated, instead of before, makes a build after a body edit in a library of rust-analyzer at least 8% faster with skipping on, and clean builds not slower.
tags:
- edit-loop
- first-build
archived: false
created_at: 2026-12-23T21:44:16.046064137+00:00
updated_at: 2026-12-23T21:44:16.046078744+00:00
kind: hypothesis
scope: GX10, our optimized compiler with skipping, tuned settings with 8 frontend threads; same compiler with and without -Zparallel-metadata; medians of 3 rounds
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
start_codegen writes metadata and then calls codegen_crate, which does not need it. After the edit in hir-ty, metadata takes 0.72 of 2.5 s there (0.28 s of it is the partition into codegen units, which code generation needs as well), and code generation starts only after that. Both can use the frontend threads. The partition and the lists of exported symbols have to be ready before the two start: a thread that waits inside the partition query could otherwise take over the metadata, which needs the result of that query.