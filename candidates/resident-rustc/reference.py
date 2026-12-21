"""Execute the embedded module independently in Wasmtime, outside GPU timings."""

from pathlib import Path
import sys
import wasmtime as w

config = w.Config()
config.cranelift_opt_level = "none"
engine = w.Engine(config)
module = w.Module.from_file(engine, "resident.wasm")
for imp in module.imports:
    if imp.module != "wasi_snapshot_preview1":
        raise RuntimeError(f"unexpected import {imp.module}.{imp.name}")
print([i.name for i in module.imports], flush=True)
linker = w.Linker(engine)
linker.define_wasi()
for folder in sys.argv[1:]:
    store = w.Store(engine)
    wasi = w.WasiConfig()
    wasi.env = [("RUSTC_ICE", "0")]
    wasi.argv = [
        "rustc",
        "--sysroot",
        "/sys",
        "--target",
        "aarch64-unknown-linux-gnu",
        "--edition=2021",
        "--crate-name",
        "sample",
        "--crate-type",
        "rlib",
        "--emit=metadata",
        "-o",
        "/result.rmeta",
        "/test.rs",
    ]
    wasi.inherit_stderr()
    wasi.inherit_stdout()
    wasi.preopen_dir(folder, "/")
    store.set_wasi(wasi)
    instance = linker.instantiate(store, module)
    try:
        instance.exports(store)["_start"](store)
    except w.ExitTrap as exc:
        if exc.code:
            raise
    if not (Path(folder) / "result.rmeta").is_file():
        raise RuntimeError("no metadata from Wasmtime")
