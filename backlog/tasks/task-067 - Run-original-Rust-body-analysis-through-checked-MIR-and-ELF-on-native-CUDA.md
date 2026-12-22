---
id: TASK-067
title: Run original Rust body analysis through checked MIR and ELF on native CUDA
status: In Progress
assignee:
  - '@codex'
created_date: '2026-12-21T20:53:00Z'
updated_date: '2026-12-22T20:45:00Z'
labels:
  - wave5
  - research
  - native
  - analysis
dependencies:
  - TASK-065
  - TASK-066
  - TASK-082
  - TASK-083
priority: high
ordinal: 70000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/resident-analysis for the primary port. Take the whole resolved input and transfer query ownership together. Adapt rustc_hir_typeck, obligation solving, THIR, MIR, rustc_borrowck and drops into indexed native device work. Keep closure families within inference roots. Connect to native code generation on device. No Wasm or intermediate host queries. Measure mechanical host rmeta encoding from completed device facts including exported MIR for codegen and CTFE, opaque types and allocation closure. A tripwire must reject host reanalysis after handoff. Distinguish this from native on-device metadata encoding. Compare inferred substitutions at output and enumerate forced earlier queries.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compile one frozen rustc_lexer input and import it from an independent stock caller. Match types, loans, CFGs, monomorphizations, native execution and one invalid borrow diagnostic against the pinned compiler.
- [x] #2 Trace one source-to-object journey with CPU stages named. Show per-root and within-body GPU work, one device-resident compilation region and no hidden callbacks. Time the entire region against pristine and an equivalent indexed CPU schedule with matched flags and report misses.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-e0af221b. Take checked resolved HIR from the dev compiler, port analysis into indexed on-device structures and compare against stock. Drive the real lexer first. Check diagnostics, real native work and usable artifacts. Reject incomplete semantics and preserve the earliest disagreement.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Use the TASK-065 dense layout as the first native analysis control and compare reusable device pointers. E-a5b8e09c is a dependency replay only. E-50adcb4d shows the importance of moving typeck and well-formedness before MIR_checking. The two measured graphs already forced 1033 and 2499 typeck roots by that point.

TASK-066 E-b350ea6b. Extend QIN1 projection for missing payloads and operand edges before using as semantic input. Include constant owner links, implicit vs explicit lifetimes and independent crate identity. No reconstruction from stock answers. Retain the earliest unsupported case, report which local providers remain unported and refuse partial artifacts.

H-e0af221b falsified by E-87080ff9. Native QIN2 candidate implemented and tested on GX10. Eight inference roots accepted of 67 in rustc_lexer, 291 primitive facts matched. Full library blocked first at Cursor::new. Unsupported impl/owner shapes (44), signatures (11), explicit generic arguments (3), type (1). No importable rlib, no host fallback. Four successful reductions emitted AArch64 and executed against stock. Both controls faster. Rejected missing imports, bad type and loan plus explicit generic mismatch. ACs remain open for complete semantics, metadata and real journey.

E-80cd4057 still rejects the complete library. Continue from the resolved cursor and stock import prerequisites. The full library also needs the remaining match, closure and generic families. Preserve both ACs.

E-23be38d7 separate borrowed aggregate candidate accepts all seven cursor methods plus constant, first failure derived fmt. It needs a private adapter. Counts cannot be added to the earlier scalar paths. E-e0c7fb3a real Cargo control still fails. Next steps need joint lowering, derived and closure families, real layout, metadata and import.

E-94a62fdf confirms declaration-only inference and device lowering through ELF on the unescape_char graph, including both closures. Nine definitions. No stock-compatible archive yet. A full input still fails first at owner 9. Do not combine with typed coverage.

TASK-103 E-3be23011 supports device inference through tokenize, 29 defs and sentinel constant, private ELF. Full request fails at 129 generated formatting impl signature. Need unification with lexer-infer escape definitions, generated trait methods, remaining user functions and generic obligations, then metadata and stock import. No AC closed.

E-ea7f4eba, E-fe68533e, E-511213e7, E-64bfd706 and E-86063bba. All 74 owners in a single resolved region after CPU expansion, resolution and external inventory. Root inference and parallel body lowering, selection and encoding, one terminal ELF. CPU supplies four forwarding MIR records, metadata, caller and link. All 71 private bodies reachable, original resolved inputs and CPU schedule checked. E-fda72271 falsifies exact instance parity. Stock emits 34 optimized downstream lexer rows across two callers vs zero via erased ABI. 142 switches still lack per-outcome checks. E0499/E0502 agree, direct loans only. AC1 remains open.

TASK-119 E-ba4b4836 maps all 623 switch outcomes per phase. 310 loan origins and 417 calls agree by owner/span/mode, including multiplicity. Individual place identity, unpaired statements, exact generic instance parity remain open.

Independent clean GX10 clone 2a7a8705bc, E-752b458f. Both upstream entry policies reached real stock callers, visibility error E0603, recovery, edited clean reference and no-op through the restricted launcher. No full coverage credit. E-0a5c1a13 shows four CPU forwarding bodies and 31 original bodies absent from the archive, E-ba4b4836 still lacks complete place and loan mapping. TASK-073 admission remains closed.

E-d45d2ab8 now covers original normalized places, CFG and loan flow. E-f50cdbb6 agrees on lifetime escape. E-005e1736, E-99809429 verify the 35 original optimized owners, EOF and exact allocations, imported and executed without host body synthesis. All 34 prior missing downstream mono rows present. Still 26 extra lexer keys and 39 other extra rows, changed direct call edges. Keep AC1 open for exact monomorphization and type substitution parity.

bbb90963 H-b7c031ab E-a7f9d7ea and H-14bd4080 E-9ed56aa2. GX10 solved all 76879 NLL regions in 3702 stock-dumped bodies. 434.328 us 8-thread indexed CPU, CUDA 331.584 us full or 228.088 us compact. Sharing heavy rows saved 13.24%, below 20%. Stock still supplies liveness, constraints and placeholder lowering. Nested obligations need enclosing scopes. The independent graph solver does not replace the original rustc query or close the source and artifact requirements.

a766a5aa GX10 live rustc_borrowck provider. H-13719150 E-8ed960fa, H-acbc10e2 E-4941d410, H-ed229969 E-0ed08130. The three release invocations in E-26d59ad0 each matched stock rlib/rmeta and all 3702 solutions. Five-program workspace, 9234 live solves for 251028 regions including 10 probes. CUDA modes bypassed CPU propagation, separate audits covered all results. All 19 fresh builds matched five stock binaries, three library pairs and the six invalid runs matched diagnostics. Median stock 2871.8 ms, matched CPU 2843.1, raw GPU 2980.2, GPU using existing components 2937.2 before ~200 ms startup. Component reuse reduced serde_derive provider time by 13.36%, missing the 50% criterion. CPU provider summed 9.91 ms over the workspace. Avoid this per-body CPU/GPU boundary for speed. The experimental driver retains stock HIR, constraints, validation, MIR and LLVM. AC1 remains open on the independent native path.

H-a149c169 E-923f9940 GX10 9834e2de. Nine CPU self profiles with identical stock rmeta and rlib pairs. MIR type checking median 75.79% and 75.32% of mir_borrowck in itertools and serde_core. Visitor 136.218 and 191.104 ms vs 0.645 and 0.833 ms propagation. Target live MIR checks and constraint generation before region inference. AC1 remains open.

H-aed46ecf E-2afbf551 supported. GX10 just mir-relations 3453e8c5 replaced 224694/260348 structural relation calls inside visit_body with CUDA consuming independently packed types. The compiler used 120196 resulting constraints. Full ordered dual audit matched and so did all 11 release artifacts and lifetime failure. H-9ffef391 E-f9ff9c87 falsified. Visitor 133 vs 117 ms itertools and 176 vs 155 ms serde_core, GPU vs matched CPU. Warm Cargo medians 2859 GPU, 2843 stock, 2763 CPU control. Remaining predicate, normalization, unsupported relation and other CPU work preclude a whole-pass claim. AC1 remains open.

H-a3e0b94c E-1f3e4d43 1ba0dc5c GX10 visitor-costs. Within the top-level CPU MIR visitor, proof and normalization account for 62.27% itertools and 59.69% serde_core. Largest single category is well-formedness at 30.798 and 47.466 ms. Structural relations alone took 4.044 and 7.285 ms. All nine rmeta/rlib pairs matched pristine. Target bulk proof including generic bounds.

H-dd337665 E-0085053f supported, H-c95f888f E-8dd5a68a falsified on GX10 793559d6. A single batch per participating compiler replaced 207159/353772 live prove_clause calls from 9049 MIR bodies across 28 invocations before codegen. All CPU reference proofs and 11 tracked artifacts matched. Independent pure WF and Sized/MetaSized only. Medians 2835.731 warm GPU, 3038.085 with startup, 2786.944 matched CPU and 2836.545 pristine Cargo ms. No speedup established. More work needed for region-dependent WF, normalization and complex trait proofs.

H-6d8bc7f4 E-adfadfd5 GX10 fede901a Nix just proof-costs. CUDA handled 58.56% of prove_clause calls, accounting for 12.52% of summed CPU proof operation time in three dual audits. Only 6.77% itertools and 5.26% serde_core. Largest retained costs are well-formedness of types containing aliases (74.575 ms) and trait proofs without aliases (74.589 ms), then references without aliases (34.701 ms). Next port the combined trait solver and normalization for generic declarations and their lifetimes. Keep whole-crate dispatch and record time coverage. AC1 remains open.

GX10 60c51eab just mir-goals (E-4b1a7f1a) now solves independent and dependent generic Rust MIR obligations on CUDA. 273747/353772 live prove_clause calls, 21211 installed edges, 8671 type tests, checked CPU effects and pristine executable/metadata parity. E-478f6df0 pilot warm 2816.780 ms vs stock 2829.996 ms failed replication. E-ff15fa27 balanced 36 builds stock/CPU/warm GPU/startup-inclusive GPU medians 2818.812/2808.883/2861.938/3059.631 ms. Won only 5 and 2 of 12. E-d9f2275a three audits gave 34.15% CPU proof time represented on CUDA. Of 80025 residual calls, well-formedness accounts for 51.00% of residual CPU duration and Trait for 38.52%. Nominal implementations and projection normalization remain important, with 7071 synchronous body submissions. Full body port and wall-time goal remain open.

E-28a6f269 three CPU audits give 40.696% by CPU duration of well-formedness proof calls on CUDA, 28.884% for the alias subset. E-f9b59309 three pristine joint workspace profiles with 28 compiler processes each. The largest isolated schedule savings now come from serde_derive (550 ms), serde (420 ms) and derive_json (240 ms), not serde_core or itertools which overlap other work. Modeled instantaneous semantic work 2.417x versus backend 1.305x, combined 5.023x. typeck_root plus mir_borrowck 1.417x and narrower type_op_prove_predicate queries 1.016x. Next prioritize whole serde_derive/serde HIR type checking and MIR checking together and the final binary backend. Retain the joint graph as a control separate from the five individual builds.

b603bc17 Nix just hir-reborrow. GX10 HIR CPU profile E-c4d9c7e6 found coerce leading in serde_derive. E-68c54edc CUDA produced 8957 checked argument adjustments including 7326 mutable serde_derive reborrows. Overlapping borrow rejected with both arguments dispatched. E-6e0d265d six blocks clean workspace stock/optimized host/HIR CUDA/combined HIR+MIR warm 2805.982/2749.878/2797.975/2763.059 ms. GPU modes each won only 2/6 vs matched host. E-93b3b602 independent pristine rustc imported the lexer, serde and proc macro, with identical caller bytes and outputs. E-679b7191 post-profile 22220 to 14506 CPU coercions, 1.709x paired local gain incl dispatch. Total type checking variable. Next target HIR trait obligation selection and method probing across roots. AC1 remains open, this mixed compiler still uses stock CPU inference, loan analysis, metadata and LLVM.

GX10 at 362a0d8a, just hir-fulfillment. E-f785ccf9 CPU profile counted 320353 predicate evaluations, WF largest family (serde_derive 33.472 of 52.809 ms). Only 26.42% of time in predicates with no type or const inference at entry. Rebuilt actual next solver inside HIR, preserving pre-analysis ABI. E-35a78c45 single CUDA batch takes 27793/35348 critical-unit WF decisions, 44.52% of original WF CPU time. E-e0c6113a medians stock 2780.977, same program host 2806.176, warm HIR 2791.320, joint CUDA 2789.454 ms. Both won 3/6 vs stock. E-a550f59d alternating obligation selection including packing and barrier 1.023x paired median on serde_derive, regressions on serde, syn, serde_core and itertools. Full Debug formatting affected metadata in exploratory diagnostic, replaced with query-free kinds. Final diagnostic replay and 14 hashes passed. AC1 remains open, coverage partial.

GX10 at 7044c554, just hir-outlives. E-04a5ebd5 CUDA checked 28961/35348 critical serde_derive well-formedness goals representing 55.66% of CPU WF evaluation and 35.35% of evaluated predicate time. Across all crates 83629/163550 WF (35.48% of WF time). CPU restores type-outlives effects, 10159 ordered pairs checked with no extra constraints. E-79e861e1 26 clean builds including audit and stock, all 14 hashes agreed, two invalid borrow diagnostics agreed. Medians stock 2832.680 ms, matched CPU 2745.633, warm HIR 2779.731 (5/6 vs stock, 2/6 vs CPU), joint 2802.393. Startup-inclusive 2978.300 and 3001.713. E-2ee398b5 selection plus proof barrier 0.811x across three paired workspace profiles, 52.49% WF share in second audit. E-c7b60aef isolated lane-zero CUDA rejection on one generic reference unit caused exit 101 with no object, normal object identical to stock. This is a proof assertion, not a production diagnostic. AC1 unchanged.

E-3ea14bd9-1790-4735-8126-d0b84b04f082 Fixed-core serde_derive replay of captured release invocation. All 18 objects matched stock. Selection including full gate 64.333 ms original solver, 62.779 ms matched CPU, 65.921 ms CUDA. GPU wins 2/6 and 1/6 respectively. Median CUDA gate 2.407 ms including 2.320 ms submit. CPU preparation and retained work still dominate. Further speed work should include the unresolved/nominal cases and inference graph.

b308ef20. Recompiled rustc_hir_analysis and extended the shared pre-codegen HIR proof batch into declaration checking. H-2dff6dda, E-a2f483b6, E-889fd831. 14,367 extra structural declarations, 8,568 composite, through the same 28 submissions. Combined 97,996 of 187,056 evaluated WF goals. GPU rejection on a declaration-only generic struct stopped rustc before object publication. Full frozen release workspace 26 clean builds with all 44 files in 28 compiler-artifact records matching stock in each. 10,159 lifetime effects checked. H-2815999e E-6353cf60 failed the timing target. Medians in ms stock 2832.645, packed CPU 2739.212, CUDA HIR 2779.104 and joint HIR plus MIR 2771.026. Startup-inclusive 2978.254 and 2968.262. Keep AC1 open. Declaration proof coverage leaves dependent lifetimes, general inference, codegen and the complete original lexer equivalence gate unresolved.

H-8ad170f7 E-09ce98d1 E-e7d12bc3 and H-c713103d E-08a37edc at bf09f497. Repeated CPU profile E-40040070 shows 566 ms type or trait on itertools and 408 ms on serde_core. GX10 just hir-sized adds 1138 Sized and 242 MetaSized obligations in the live HIR batch including 808 in itertools and 423 in serde_core, with no new submissions. 99376 of 371012 observed selection evaluations total, 74.666 of 463.363 ms original audited CPU duration. All 44 files in 26 builds matched. Device-only forced failure of one original lexer Sized proof blocks the object by assertion. Warm Cargo medians stock 2859.597, matched CPU 2817.199, HIR 2811.650, HIR plus MIR 2801.467 ms. HIR won 2/6 and joint 3/6 against CPU, no reliable GPU gain. Keep open. More expensive inference, aliases, normalization and region effects still rely on CPU.

GX10 e6640339. CPU profile E-6756422f found 54584 retained ordinary known-type trait calls. New native hir-bounds path resolves another 49520 goals in the same 28 crate proof submissions including 54 requiring blanket impl premises. In audit 148896/371012 accepted, 98.907/406.010 ms summed CPU solver time covered. E-243b04aa matched 44 artifacts across 26 builds. E-be5a5c45 forced real CUDA rejection, no itertools object. E-1a43aa15 median fresh stock/CPU/CUDA HIR 2866/2801/2808 ms. CUDA beat matched CPU 2/6 only. CPU still resolves and filters candidate rules, handles inference and retains most solver time. Private frozen prototype only, no full rustc or GPU-specific win.

H-7691227f E-5f2180e1 post-port self-profile falsified. Median CPU type and trait interval unions stock/matched CPU/CUDA HIR in ms 427.684/564.075/555.705 itertools and 612.997/623.489/631.086 serde_core. All 1033 and 2499 typeck_root queries remain on host. Next target whole-body inference, checking and resulting adjustments, preserving query and region semantics. Check reductions in emitted host queries and release wall clock separately.

4d4971d0 GX10. hir-bodies now supplies 622 whole forwarding body results across 26 real serde_core receiver types. Stock type checking runs on 1877 of 2499 roots on fast path. Audit checks every replaced TypeckResults fingerprint and region obligation set. E-6f532406 exposed 11 lazy-cache misses on parallel isolated replay. E-1721da1c corrected publication before analysis, checked consumption before codegen, 20 builds matched 44 artifacts, forced denial prevented publication. E-c88d3159 final stock/CPU/CUDA workspace medians 2785.586/2838.632/2861.243 ms. E-784880cb isolated serde_core with actual Cargo command 842.121/833.436/833.145 ms, GPU body query interval 185.242 vs 195.554 stock. GPU won only 2/6 against same CPU there, 1/6 on workspace. CPU retains collection, materialization, other bodies, MIR and LLVM. Private forwarding prototype, no claim of full lexer, full compiler or GPU-specific acceleration.
<!-- SECTION:NOTES:END -->
