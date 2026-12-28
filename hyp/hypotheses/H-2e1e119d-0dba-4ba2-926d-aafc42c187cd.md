---
id: H-2e1e119d-0dba-4ba2-926d-aafc42c187cd
title: 'A byte-identical copy of the finished toolchain checks faster after an edit than the original that the build wrote: at least 4% less time for cargo check after an edit in uv'
tags:
- page-cache
- install
- check
archived: false
created_at: 2026-12-28T01:01:53.117465418+00:00
updated_at: 2026-12-28T01:01:53.117497981+00:00
kind: hypothesis
scope: cargo check after an edit inside a function (save), and builds after it, on GX10
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
Seen in the control series cast-fix.jsonl of 2026-12-28 (10 rounds): the version with the cast fix needed 9% more time than the one before for 'save' in uv, and 1% to 2% more in the other three projects (slower in 27 of 40 pairs), while builds were equal. The fix is in the Cranelift backend, which a check does not run. The two folders also differ in how their files came to be: out-next was written by the build (a linker writes through mmap, in small pages), out-readme is a copy made with cp (large sequential writes). The page cache can hold a file in larger pieces if it was written in larger pieces, and then the processor needs fewer address translations for the 500 MB driver. If that is so, build.sh only has to copy its result once. The other explanations are chance and the version ID of the wrapper.