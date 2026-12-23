---
id: H-329e4fad-a23a-4d2c-80f6-8a7f3fe8d8eb
title: Writing complete metadata before the checks of function bodies, inside one rustc and with stock Cargo, makes a first build at least 1.13 times faster.
tags:
- first-build
- early-metadata
archived: false
created_at: 2026-12-23T17:57:00.646932997+00:00
updated_at: 2026-12-23T17:57:00.646940412+00:00
kind: hypothesis
scope: GX10, ten fast cores, rustc 1.99.1, first clean dev build of ripgrep through Cargo with an empty store
assumptions: ''
lifecycle: draft
untestable_reason: ''
---
The variant that needs no change in Cargo: early.rs, a driver, writes complete metadata right after expansion and then runs the remaining checks. Only for crates without an incremental cache. The driver drops the list of shared generic instances.