---
id: H-e4eeb8c4-f9cf-4b0e-99dd-cb4db8c65d31
title: Branch hints written by hand add less than 1 percent once rustc is built with profile guidance.
tags:
- first-build
- pgo
- branches
archived: false
created_at: 2026-12-23T17:37:32.186557816+00:00
updated_at: 2026-12-23T17:37:32.186569577+00:00
kind: hypothesis
scope: GX10, ten fast cores, rustc 1.99.1, first clean dev build of ripgrep through Cargo with an empty store
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
Compared with the official rustc 1.99.1, mold, huge pages, 8 frontend threads, no incremental cache and line tables only: 2.21 s (settings.py summary). The compiler already gets the likely direction of each branch from the profile. Hints could only help where the training runs differ from a first dev build.