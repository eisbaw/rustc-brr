---
id: TASK-051
title: Compile an unchanged published Rust dependency directly from its source files
status: Done
assignee:
  - '@unicode51'
created_date: '2026-12-21T10:40:00Z'
updated_date: '2026-12-21T15:51:00Z'
labels:
  - wave4
  - whole-crate
  - compiler
  - dependency
dependencies:
  - TASK-050
priority: high
ordinal: 52000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/source-unicode for the complete pinned unicode-xid 0.2.6. Extend the GPU frontend through module resolution, the UnicodeXID trait implementation, character literals, statics, slices, binary search and closure instantiation. Supply pinned dependency declarations and reusable unspecialized library sources or templates with provenance. Include all preparation and initialization costs.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Compile all unchanged registry source files under the frozen features and profile. Compare device objects, statics, relocations and reachable generics with a matched CPU materialization. Demonstrate both GPU entry points execute in an unmodified Rust client on every scalar.
- [x] #2 Prove the source compiler never imports a host-selected body or a CPU-specialized search routine. Mutate a predicate and a table index in separate safe controls. Reject stale library inputs, report all CPU stages and retain GX10 evidence in Hyp.
- [x] #3 Frame a bounded file bundle and unspecialized library inputs. Resolve modules and active cfg on the GPU. Verify device-derived dep-info, public UNICODE_VERSION and both inline trait calls. In separate disposable path copies change tables.rs alone, then the library template at the same path. Require redispatch, changed input identity, stale reply rejection and parity with clean builds.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Frame raw module, cfg and unspecialized slice template inputs. Implement device module resolution, trait method and predicate parsing, closure-based search specialization and static ELF output. Encode GPU signatures and version into pinned rustc metadata. Test stock consumers, edit controls, traces, and negative mutations on GX10.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Pre-implementation QA + architecture review at 616db92ce. See TASK-050 trivial_const route for UNICODE_VERSION via 24 aligned little-endian bytes in ConstValue::Indirect. Use Allocation::from_bytes(bytes,Align::from_bytes(8).unwrap(),Mutability::Not,()), tcx.mk_const_alloc then tcx.reserve_and_set_memory_alloc. Test const context. Build declaration-only AST for pub trait UnicodeXID with required methods, no impl bodies. Inject real GPU impl and method IDs with tcx.create_def(…, DefKind::Impl{of_trait:true} / AssocFn, …) under the correct parent before definitions freeze. Add bounded EncodeContext rows before LocalDefsRemapping::new, handle those IDs separately in encode_def_ids, and insert the char impl in encoder.rs:2347 encode_impls (ImplTraitHeader + SimplifiedType and index). Encode method assoc_container=TraitImpl(Ok(trait_method_id)), impl.associated_item_or_field_def_ids, defaultness, generics parent, fn_sig(char)->bool, type_of, codegen_fn_attrs.symbol_name, exported symbols, no optimized MIR. decoder.rs:1420 derives has_self from fn_arg_idents[0] == kw::SelfLower. Avoid -Zbuild-sdylib-interface, rustc_ast_lowering/src/item.rs:1342 fabricates loop bodies. tcx.definitions() implicitly runs required_analysis (context.rs:1644). Consider declaration-only provider via override_queries so no hidden full_analysis. Verify downstream UFCS, method syntax and generic T: UnicodeXID execute both real ELF symbols, reject invalid type. GPU7 wide.rs:163 and :598–661 resolves upstream method symbols via tcx, retain impl metadata.
Use check.unicode_source('unicode-xid','0.2.6') for lock/package and all src bytes, 2015 edition, cfg feature="default", no_std. Active lib.rs + tables.rs only (test/bench disabled). Require both in dep-info along with template/sysroot/worker, two same-path swaps and no stale .rmeta/.rlib. Use whole-instances/client.rs unchanged with pristine compiler for every arm. Cross-check all 1,112,064 bytes with an independent expansion of the two literal tables; counted 684/800 inclusive ranges, 141,246 start and 144,522 continue scalars. Check both table pointer targets and lengths, multiplicities and actual calls. Reuse probe.require_trap for methods and generic search and graph.EXTRA for α and a+combining mark. The frozen ASCII compiler input never dispatches predicates. whole-lexer/check*.py:49 explicitly consumes .rmeta, then links via -L. Pinned library/core/src/slice/mod.rs:3000 uses FnMut with captured char, Ordering, get_unchecked, select_unpredictable, no early Eq exit and Result<usize,usize>.is_ok. Bind an unspecialized template with provenance. Add a different closure and element type including empty, singleton, duplicates and insertion to expose hard-coded range search.
Stock collector.rs:1090 links ForeignItem directly (049), but :1108 only links genuine assoc methods if tcx.is_reachable_non_generic or upstream mono. Include each method as ExportedSymbol::NonGeneric in final rmeta/rlib exported set as well as an ELF global, or the client can request nonexistent MIR. Reuse whole-instances/specialize.hpp:146,214 only downstream of a new source-owned worklist. Its :101 discover traverses already-specialized host facts from whole/instances.rs:302–429, including CPU Instance::try_resolve, so it cannot establish source-owned selection by itself.

TASK-050 handoff at 6b8e98f5a. A production path for declarations without host body checks is now exercised for enum tags. See compiler/rustc_driver_impl/src/gpu/whole/library.rs guard and library/types.rs with custom required_analysis freezing only declarations and trivial_const provider serializing GPU discriminants. Preserve no_std, confirm -Zls=root no std. Extend the provider to serialize tuple constants as ConstValue::Indirect. Consider handling trait method records via tcx.create_def and rustc_metadata. The GPU grammar uses source-types/catalog.hpp and instantiate.hpp to lift scalar captures and intern keys by stable caller and postorder edge. Complex grammar extensions can use a separate indexed typed MIR producer with source-only facts. Keep legacy SRC3 working and run just source-types in the GX10 Nix shell. Benchmark gate source-types/check_types.py exercises every specialization via disposable traps. Do not send the host a device item count or any other intermediate result.

Fork 50a9d3378c48766896e69e5f23e8d6b820b7db0f. SRC4 module bundle and generic slice template compile through GPU typed MIR into native ELF with API4 declarations. Host makes metadata with actual trait method IDs and serialized constant tuple. E-28cc92e0 records GX10 runs/source-unicode-yt09od80. All 1,112,064 scalars, seven native traps, both exposed trait methods, two pointer relocations and table bytes matched. Independent predicate, index and template mutations changed outputs. Same-path edits redispatched on explicit invocations and rejected stale replies. GPU worker replay had one HtoD upload. Cold GPU 352.06 ms vs pristine 35.37 ms diagnostic, no speed claim. Module scan and table lowering are mostly serial. Restricted grammar and forced materialization documented. Initial encoder, host query and malformed sanitizer-log failures fixed. Local QA gates, bundle restore, Hyp, GX10 just source-unicode source-types source-rlib whole-instances whole-lexer and sanitizer replays passed. Cargo route remains TASK-052 and hardening TASK-057.
<!-- SECTION:NOTES:END -->
