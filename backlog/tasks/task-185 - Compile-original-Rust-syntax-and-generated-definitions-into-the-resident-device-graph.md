---
id: TASK-185
title: >-
  Compile original Rust syntax and generated definitions into the resident
  device graph
status: In Progress
assignee:
  - codex
created_date: '2026-12-22T15:57:00Z'
updated_date: '2026-12-22T22:31:00Z'
labels:
  - research
  - wave21
  - native
  - cuda
  - frontend
dependencies:
  - TASK-183
priority: high
ordinal: 188000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-source-graph. Continue TASK-171 and TASK-178 from the first blocked source node. Move expansion, resolution and expression construction together into indexed device arenas. Feed the resident inference, MIR and object path with no host-supplied local answers. Keep the 11-body private scalar executable as the prior control.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compile the original three Rust files and a fresh edit through the full graph. Compare all 74 original owners, generated Clone, signatures, expressions, substitutions, closure captures and loans against an independent pinned oracle. Include a renamed binding, invalid import and escaping reference. Inspect cold and warm opens and packets with the TASK-171 allowlist. Reject hard-coded paths, reply tables and injected projections. Include previously unseen branch, closure and public type edits. Derive a separate stock inventory per edit and require a new generated owner beyond the two fieldless Clone cases.
- [x] #2 Demonstrate device inference and MIR through a native artifact beyond the 11 original bodies including generated code. Compare GX10 with identical CPU data layout and the projected path including transfers and remaining metadata. Report the first rejection, all affected owners and mismatched diagnostics. Keep original admission work open unless the full criteria pass.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Use a separate lexer-source-graph candidate to parse nominal types, resolve nested fields, check derive obligations and emit generated definitions from raw bytes into the resident object. Compare generated bodies against independent original and edited Rust callers, then extend the remaining expression and signature graph. Retain the scalar source control and all open requirements.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-e2d7aadc E-e92ef450 supports generated-body subset. See first failed oracle E-d8a5707d. GX10 Nix just lexer-source-graph at 646a0f9. Reached 30/74 original bodies from bytes including all 21 generated definitions, 36/80 on a new payload enum. Six invalid sources matched primary locations. All native and candidate hashes verified. CPU indexed 0.402 ms vs GPU 1.218 ms. Device expansion 0.564 ms. E-4c7817c5 full projected lexer path has different work including 16.99 ms projection and 9.62 ms encoding on host. No speedup claim. Private packed caller handles validated active enum payloads, with trusted buffer sizes. Only direct local reference escape tested. Keep AC1 open. 43 unsupported signatures beginning Token::new at lib.rs 1502 plus byte_from_char. All original bodies have trees but this is not structural HIR parity for blocked functions. Require independent unmodified macros, guards, canonical desugaring, captures, complete substitutions, loans, original ABI and metadata. No closure of TASK-171 or TASK-178.

H-74e76782 E-b9127b53 2800720c9 passes 46 explicit original declarations and 31/74 bodies. Fresh constructor, callback and invalid edits. Native packed Token construction with 284 original comparisons to a public stock literal. Warm CPU 0.406 ms GPU 1.254 ms. 62.7% of traced kernel time uses one thread per block including expansion 0.556 ms. AC1 remains open. Feed resolved types to executable lowering for 42 bodies starting at strip_shebang and handle byte_from_char, closures, macro and borrow parity.

H-cdd7cee6 E-34d6e775, 02dbd855e. From raw Rust through device typed expressions, private IR and AArch64: strip_shebang and every original cursor method including UTF-8 bump, Option residual, mutable place updates and the nth_char to chars call. 39/74 original bodies, 437 comparisons across the new bodies for each of 14 valid variants. Seven invalid inputs retained. Warm CPU 409 us vs CUDA 1255 us. Expansion 558 us. Keep AC1 open. Trusted private ABI. Next source rejection first_token depends on advance_token, 34 unsupported and one unbound byte_from_char. Still need original borrow, closure and method-substitution parity, not only tested cursor loans or signatures.

H-31cc8180 E-3739fcaa on 6fc3085a. GX10 original warm GPU 1255→1081→930 us with independent blocks then match arms. One-core CPU 401→418→423 us. All 21 complete responses match across modes. Nsight saw one upload and final download, no intermediate. AC1 remains open, 39/74 original bodies emit code.

H-7a9b7e11 E-3ee3a4de, 5a883be6. GX10 just lexer-flow reaches 50/74 from bytes. Eleven more native cursor methods including nested comments, guarded string matches, decimal and hex loops, identifier predicates and a direct call from float_exponent. 54 direct calls verified. 429 stock comparisons on each of original and edited source. Wrong assignment withholds both methods and points at the RHS. One upload and terminal result. Median 443 us indexed CPU and 1070 us CUDA. Private release ABI only. Keep AC1 open. 24 owners remain including advance_token, lifetime_or_char, number, raw_double_quoted_string and public entry paths. E-40040070 E-46c6e225 independently repeat the stock bottleneck and projected Cargo replacement. CUDA 145 ms vs stock 320 ms and indexed CPU 137 ms. The raw candidate still does not replace that host projection.

H-ddc1de7a / E-ac1a8905 and H-47725e57 / E-96d855ee. Raw source now reaches 55 of 74 including first_token, advance_token, number, lifetime_or_char and raw_double_quoted_string. All six stock GX10 profiles rank number top among named LLVM pass inputs. Original SHA identical for CPU, serial and warp GPU, linked AArch64 verification, 7717 tokens through both entries, edits and transitive rejection. GPU service 2237 to 1647 us remains slower than matched CPU 481 us. Private ABI on trusted inputs only. AC1 remains open including scan_escape, closures, all-owner semantics, full oracle and edits.

7fc18fa3 H-afdf7135 E-9f5490ef. Original tokenize and its anonymous owner now compiled in one CUDA graph. Warm GPU 1678.266 us vs same CPU 490.161 us, 57/74 owners, verified indirect entry, capture and advancement, fresh stop branch and both renamed bindings, transitive rejection. Missing 17 owners in unescape, complete original semantics and full cross-crate publication still open.

9b8cc7a5 H-55debebe E-2afe3ad9. 60/74 emitted after porting unescape::scan_escape, its captured error and unescape_char_or_byte. Independent inventories for both source versions match all 74 owner paths/kinds/spans and 46 declarations. 358 exact comparisons of scalar or error and tail per valid case. Both source edits reach native output, signed calls and linked code verified. Warm GPU 1681.689 us vs CPU 518.112 us. First missing owner unescape::unescape_char. 14 missing overall, plus general semantics and ABI. Keep AC1 open.

3d34f9ac H-10653d32 E-05110bb9. 65/74 owners with public character and byte results. Linked 26 flow symbols and checked 74 public comparisons per version, including error offsets on original and distinct edits. Warm CPU 513.785 us, GPU 1866.209 us. Remaining nine owners cover generic callbacks, cooked and raw strings and whitespace skipping. Still missing broader IR, ABI and generated-definition parity. AC1 open.

72dcdb04 H-07d89a07 E-5ce22a73. Device-wide name index and parallel enum layout preserve all measured results including original E-05110bb9 response. 1867.745 to 1705.769 us paired GPU medians, 8.62% median paired savings. Below 10%, CPU scan 518.080 us. GPU body pass 618 us, dependency and object offsets 128 us. Coverage unchanged.

ec3ba855 H-e0883d74 E-46c7dde4. Warp dependency masks cut graph offsets from 127.520 to 7.520 us, paired warm raw GPU source compilation 1705.904 to 1597.697 us, median paired savings 6.42%. CPU 520.896 us. Same 65 original, 65 edited and 58 broken owners. Remaining nine in raw and cooked string callbacks.

59cdb4d4 H-6392a734 E-e6b43313. 74/74 emitted and linked including callbacks for all string APIs. 562 original and 580 edited callback events agreed with stock, exact 57096/57224 linked bytes after two Unicode relocations. Negative digit case retains 67. CUDA 1449.377 us vs 528.840 CPU. AC1 remains open for all expression, closure, loan and substitution checks, new owner, public type and callback-specific rejection.

H-ec67a89b E-e852501e at 687064a1. GX10 emitted 74/74 and 80/80 bodies from original and novel source. Six new nested payload derives tested on ten values, eight captures compared by binding and specialized type over 11/12 uses, scalar, view, packed ABI and flow probes use one object. Both loan conflicts, missing Clone, import and escaping local matched primary offsets. Three E0308 callback changes blocked the two affected exports but missed primary offsets. Warm CPU 528.639 us vs CUDA 1446.9815 us. Keep AC1 open for full flow expression and substitution parity, loan equivalence and diagnostics.

H-d3e5c921 E-37dad0c1 f4b37a07. Warp delimiter matching on GX10 reduced the kernel from 136.032 to 6.208 us and recovered 8.94% of whole CUDA request latency in six alternating groups. Seven complete response comparisons matched. Warm CPU 529.863 us vs CUDA 1313.3745 us. Body compilation 483.488 us and block parsing 183.328 us lead remaining GPU costs. No Cargo speed claim.

H-695f8d4c E-a31fd874 00a8d0da. Shared body staging recovered only 3.02% of whole CUDA latency. Six paired groups and complete 74/80/67 response comparisons passed. Separate clock measurements isolate the ordered walks in advance_token (1349567 cycles) and scan_escape (1176190). Both contain large match expressions with independent arms. GPU 1274.935 us vs matched CPU 542.1995 us, no Cargo metadata.

H-f7f93b46 E-e4f4e8a3 d66cd886. Four warps overlapped inside advance_token and scan_escape, lowering 35 and 10 arms. Three same-SM traces per source confirmed common overlap and byte parity. Incompatible arm removed four affected exports. Complete GPU requests lost 2.96% vs shared staging, 1273.143 to 1311.0795 us. Body kernel rose to 479.872 us and scan_escape is now the longest walk. Keep the shared body worker as the faster measured control.

H-e915c15b E-b4029831 on GX10. Parallel lookup plus qualified variant indexing added 1.66% to whole CUDA time in six alternating groups (ordered 1277.784 us, candidate 1298.904 us). Binding kernel 17.888 us with body kernel unchanged at 440.704 vs 439.488 us. Matched CPU 538.696 us. Byte agreement on original, edited and broken responses and all four missing exports for E0425. Private AArch64 probes passed. Keep the ordered shared worker. Original loan, substitution and expression parity remain open.
<!-- SECTION:NOTES:END -->
