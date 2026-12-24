---
id: E-19adec77-675c-4bf0-b379-dcdb9fa8b2fd
title: 'A panic aborts a program built with Cranelift: catch_unwind catches nothing and Drop does not run'
tags: []
archived: false
created_at: 2026-12-24T09:55:52.092323194+00:00
updated_at: 2026-12-24T09:55:52.092339477+00:00
kind: evidence
source: candidates/suite/works.py and a program of ten lines, GX10
locator: ''
observed_at: 2026-12-24T09:55:52.003351895+00:00
---
rust-analyzer diagnostics on one of its crates ends with 'fatal runtime error: failed to initiate panic' and SIGABRT; with LLVM the panic is caught and reported. rustc builds the backend without its feature 'unwinding', 'for performance reasons'. With default = ["unwinding"] in its Cargo.toml, the small program prints the same as with LLVM. The programs of the other projects did the same work.