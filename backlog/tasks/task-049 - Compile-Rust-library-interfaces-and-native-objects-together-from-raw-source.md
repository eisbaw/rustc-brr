---
id: TASK-049
title: Compile Rust library interfaces and native objects together from raw source
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T10:40:00Z'
updated_date: '2026-12-21T15:12:00Z'
labels:
  - wave4
  - whole-crate
  - compiler
  - metadata
dependencies:
  - TASK-048
priority: high
ordinal: 50000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
E-71e4e698 achieved 16.225× for warm object generation with no metadata. In candidates/source-rlib use the fork and one GPU-resident source compiler to produce a typed public interface and the native definitions together. Translate the finished interface to the pinned rustc metadata format. Keep any host encoding purely mechanical and document its cost. Internal experimental format only.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Build the unchanged inventory library and the 512-function library from source into rlibs. An independently compiled rustc client must import them by normal Rust paths, link and execute every export without generated extern declarations. Match the independent models and reject wrong arities and types.
- [x] #2 Trace the original input, device-owned interface and object, and metadata publication. Guard all host body processing, including metadata-only invocations. Prove a stale interface or mismatched symbol fails before accepting a result. Report costs and unsupported syntax in Hyp.
- [x] #3 Bind rmeta, dep-info, archive and ELF to one crate disambiguator, input and profile. Verify normal --emit=dep-info,metadata,link and metadata-only requests with stale and invalid invocations, including a target alias. On infeasibility retain the smallest failure and return to planning without silently running host body queries.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Compile raw bytes plus scoped identities into device-owned interface and object. Verify both together before rustc encodes body-free declarations. Exercise stock clients and independent controls on GX10.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Pre-implementation QA + architecture review at 616db92ce. Seek body-free, mechanically constructed rustc_ast declaration interface on LIBRARY side after final GPU reply at driver_impl/src/lib.rs:365 before passes::parse. Each GPU-verified public export becomes a safe ForeignItem in an unsafe extern "Rust" block with #[link_name = <device symbol>], primitive/reference signature, no body, no generated client externs. Disclose ForeignFn semantics. rustc_ast/src/ast.rs:3349 ForeignMod{abi:Some(Rust StrLit),safety:Safety::Unsafe(..)}, :4157 Fn{body:None,..} with header.safety Safe and ext None, attr::mk_attr_name_value_str(:703, sym::link_name). rustc_codegen_ssa/src/codegen_attrs.rs:85 sets symbol_name, rustc_metadata/src/rmeta/encoder.rs:1542 encodes it, rustc_symbol_mangling/src/lib.rs:238 honors it. Test pinned tests/ui/foreign/foreign-safe-fn-arg-mismatch.rs. Feed only declaration crate into create_and_enter_global_ctxt. Assert tcx.hir_body_owners().next().is_none() and tcx.mir_keys(()).is_empty() before metadata. For metadata-only use Linker(None,false) with !outputs.should_codegen() or stop after finish_and_emit_metadata. gpu.rs:636 requires Exe, don't call destination there. Whole::emit(...,Some(obj)) skips validate_options, run option checks independently. Reuse Linker::codegen_and_build_linker with gpu_only + ELF. rustc_codegen_ssa/src/back/link.rs:552–605 emits wrapped lib.rmeta and separate rmeta-link member naming the object. Track raw input explicitly via sess.file_depinfo and worker/selector env even when unset before passes::write_dep_info. Derive symbol scope via StableCrateId::new(name,false,sess.opts.cg.metadata.clone(),sess.cfg_version).as_u64() per passes.rs:988. Disambiguate private symbols too. Increase lex.hpp NameWords=36 if needed. Validate exported symbol-set equality and ABI tags independent of FNV exchange. Fail malformed/duplicate rows before metadata emission.
Test whole-hir/client.rs unchanged (4 exports) and all 512 ordinary model calls. Test private minimum rejection, wrong arity, &u64 vs &mut u64 and usize vs u64, require exact undefined references per client object, exactly one matched archive definition, execution and trap/wrong-result canary. Check --extern .rlib alone without sidecar (locator.rs:676 rejects stub) and .rmeta alone for check, mixed stale pair and renamed duplicate versions. Instrument process tree and body queries, require a malformed body device diagnostic for metadata-only too.

rustc_metadata/src/fs.rs:37+ publishes .rmeta and Cargo notification inside finish_and_emit_metadata before archive creation. Validate full typed interface and object, worker/request identity and aliases before this call, stage ELF privately. Include input identity (source + active configuration, independent of emit/output paths) in GPU-produced symbol namespace alongside stable crate ID so old metadata cannot silently bind a new private implementation. Exercise mixed old .rmeta/new .rlib downstream, safe fn pointer coercion, borrow/argument misuse, private-item access failure, two differing -Cmetadata versions linked together. rustc_metadata/src/rmeta/encoder.rs:754 and prefetch :2680 always request exported_generic_symbols(LOCAL_CRATE). rustc_codegen_ssa/src/back/symbol_export.rs:340 calls collect_and_partition_mono_items on codegen rlibs, even empty. For source-interface sessions with no public generic exports override its local provider to return &[] and arm a fatal collector provider to prove no host instance selection. Make extensible for later GPU ADT, const / trait metadata.

Fork 3be8b26c1. The source compiler emits SRC2 typed symbols and adjacent declaration rows in the completed ELF. A body-free foreign function AST feeds declaration checks, rustc metadata and archive writers. An explicit pinned ABI plus --sysroot supports unmodified upstream clients. There is no metadata schema change. E-5940a1d9 and D-4222f604 document GX10 release exit 0 for just source-rlib, 384 + 512 model cases and all 516 public references, combined and standalone metadata, process/query traces, Nsight replay, serial and parallel GPU layout, memcheck/synccheck/racecheck, deliberate ABI/identity/output/dispatch faults. Also just whole-source and whole-cargo exited 0. QA + architect GO after fixing unnamed-selector fallback, print/link bypass and aliased object temporary. In early development source map registration was missing and stock clients rejected native-fork metadata. Standalone shared links remain unsupported. Cold worker startup erased kernel gains on both direct builds. No Cargo speed claim.
<!-- SECTION:NOTES:END -->
