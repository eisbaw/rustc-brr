# Resident rustc

TASK-059 asks whether the upstream compiler driver and its normal query providers can execute together on GX10. The executable starts at `rustc_driver_impl::main` from the pinned [fork](../resident-mir/rust). Cargo builds its reachable Rust dependencies as **one wasm32-wasip1 program**, without the LLVM feature. The CUDA interpreter executes that program from raw input files. Rustc itself parses, expands macros, resolves names, checks types and borrows, computes MIR and constructs metadata. The native path also asks rustc for monomorphization, ABI, layout and optimized MIR. GPU7 generates AArch64 code and ELF relocations on the same device.

This proves a path through rustc on a GPU. It does **not** establish support for all of rustc or an acceleration. The expensive driver and query work runs serially in one CUDA thread per crate, with interpreter dispatch and frequent accesses to device memory. Independent crates can overlap. GPU7 uses blocks per symbol and lanes per operation. A busy GPU counter alone tells us little about useful throughput.

## Reproduce on GX10

Follow [measurement setup](../crate-batch/README.md#measurement) for the pinned stage 1 control, release candidate, source sync and fingerprints. The development fork needs stage 0 from `just build`. Use `nix-shell` for the development environment on both machines. Bootstrap and Cargo build directly in persistent directories.

```sh
# On the source host, after restoring matching checkouts
nix-shell --run 'just sync pin-inputs'
# In ~/topics/rust_gpu_accel on GX10
nix-shell --run 'just resident-rustc-check'
```

[build.sh](build.sh) uses the matching Rust beta WASI standard library pinned by SHA-256 in the fork's `src/stage0`, a locked Cargo graph and the control's version string for target metadata compatibility. The real fork revision is recorded separately. It validates the module with Wasmtime 40.0.0 (Apache-2.0 with LLVM exception, AArch64 Python wheel pinned by digest) and embeds the validated bytes into both launchers with GNU binutils. The test machine also supplies CUDA 13 tools, the system GNU compiler and linker, Python with pip, strace, Nsight Systems and Compute Sanitizer. Initial setup downloads the std archive, wheel and missing Cargo dependencies. Check the printed SHA-256 values for the artifact and each launcher.

Build only with `just resident-rustc`. In `runs/resident-rustc`, every input is a directory mounted at guest `/`. Include the unmodified stage 1 target `*.rmeta` files in `sys/lib/rustlib/aarch64-unknown-linux-gnu/lib`. Use a fresh output directory name. Fixed arguments enforce the target, edition 2021 and output mode.

| Command | Required source | Published result |
| --- | --- | --- |
| `./gpu metadata in out` | `test.rs` with any additional modules | `out/result.rmeta` for crate sample |
| `./gpu object in out` | `test.rs` with main | `out/result.o` for an optimized executable |
| `./gpu graph in out` | `lib.rs` for bench_input and `main.rs` for tiny | `out/result.o` after two Rust compiler invocations on device |
| `./cpu metadata in out` | same files as GPU metadata | CPU interpreter control |

Append further input/output pairs for up to four independent guests, or two graphs. Each graph builds its dependency, installs the resulting metadata in a fresh compiler instance and passes it via `--extern`. The tested dependency exports a constant and requires no linked code. A failed guest publishes nothing and makes the batch exit nonzero. Successful independent peers can still publish. Invalid compiler configuration or transport failure aborts the process. Do not supply stale outputs, symlinks or reserved paths `empty`, `program.idx`, `result.o`, `result.rmeta` or `libbench_input.rmeta`.

## Execution boundary

1. The host decodes the trusted module and prepares code, tables, argv, VFS data, stacks, memory and capacity-bounded output arenas. Every invocation includes this setup. Workspaces and sysroots are copied per guest. Code and the immutable indirect call table are shared. [decode.hpp](decode.hpp) accepts only the instruction forms and import layout required here. It is not a general Wasm validator.
2. [vm.hpp](vm.hpp) interprets structured control, loops, indirect calls and memory operations using indexed frames and labels. [vfs.hpp](vfs.hpp) implements the preview1 services used by this driver entirely in device code. The only import namespace is `wasi_snapshot_preview1`. Its 26 names are enumerated by the decoder and independently printed by [reference.py](reference.py). The surface includes argument and environment access, file descriptors, path operations, directory enumeration, a synthetic clock, deterministic non-cryptographic random bytes, scheduling and exit. Unknown imports and unsupported operations fail closed. No process or compiler service is exposed. The environment is restricted to `RUSTC_ICE=0`.
3. [run.cu](run.cu) launches each batch once. Normal compiler errors print guest diagnostics before the panic-abort WASI build traps. On success in object mode the fork writes its GPU7 image to a private device file after validating codegen options. The launcher consumes it only after successful driver exit including final lint checks. [native.cu](native.cu) validates the image, simplifies MIR, lowers operations, plans sections and emits the object on the same CUDA stream. Launch dimensions use fixed capacities. The host never receives the image or reads sizes or status to launch another pass.
4. The host waits for completion and receives diagnostics, counters and final artifacts. The test harness uses the system linker and the pinned Rust standard libraries for executables. No CPU rustc invocation supplies application compilation work. Independent controls and comparisons are outside the GPU path. The separate [Cargo mode](../resident-cargo/README.md) uses the same launcher with up to 96 guest arguments, public artifact selection and a private link request. Its empty-module marker requires an empty library mono partition.

## Checks and boundaries

[check.py](check.py) draws inputs after embedding the compiler. It compares edited multi-file generic macro crates against an independent Wasmtime invocation and the CPU interpreter, then imports the GPU metadata into pristine stage 1 rustc. The same device launch checks type and lifetime errors. A separate mixed object launch tests a generic std program and a denied unused feature. The graph probe consumes unchanged frozen [tiny](../../benchmarks/tiny/src/main.rs) and [bench-input](../../benchmarks/bench-input/src/lib.rs). It checks stdout, exit status and normalized panic diagnostics against native rustc. It poisons compiler lookup, checks process execution with strace on the metadata run, and verifies the CUDA kernels and direction of all Nsight transfers on the graph. The memcheck probe deliberately exhausts fuel early to verify rejection without publication. See Hyp H-5e95665b for raw commands and timings. These are isolated diagnostics, outside the paired Cargo protocol.

The operating envelope is trusted local compiler sources, guest artifacts and inputs. There is no security sandbox. Each guest is limited to 2 GiB linear memory with a 32 MiB guest stack, 65,536 VM frames, 192 VFS nodes, 128 descriptor slots, 255-byte paths, twelve 8 MiB file slots and a 64 KiB diagnostic log. The default fuel is ten billion instruction dispatches. GPU7 allows at most 1,024 symbols and 120,000 operations subject to the 8 MiB image, layout, ABI and [other validation limits](../whole-lexer/image.hpp). Unknown codegen features or unsupported Rust programs can fail. The Wasm guest itself cannot unwind. The emitted native program supports the GPU7 unwind paths tested here.

No LLVM port, arbitrary target options, dynamically loaded procedural macros, build scripts, general dependency object linkage, full Cargo CLI, incremental compilation of guest inputs, interactive I/O or general WASI compatibility is claimed. The WASI-specific fork changes run session globals inline, use the mounted sysroot and supply AArch64 feature defaults without LLVM. Standard library code is built separately on the CPU and consumed as normal target metadata and native libraries. Only the tested std uses are established.
