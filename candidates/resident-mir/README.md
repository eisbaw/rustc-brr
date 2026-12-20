# resident-mir

Primary candidate. The `rust/` submodule is the editable compiler fork. Its local branch is `gpu/resident-mir`. Use the [development configuration](dev.toml) for fast iterations and a separate matched build for performance trials.

Investigate the handoff around `mir_drops_elaborated_and_const_checked` and `run_optimization_passes` in [rustc_mir_transform](rust/compiler/rustc_mir_transform/src/lib.rs). Preserve query semantics for CTFE and metadata consumers. Test whether a packed crate and explicit type facts are enough to produce AArch64 objects without recurring host queries. The actual boundary depends on TASK-003 and TASK-004.

Hyp H-ca89e765 covers the complete path. The current fork is unchanged upstream Rust.
