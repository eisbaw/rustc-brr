"""Recompile the actual pinned rustc_borrowck provider without rebuilding LLVM."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
sys.path.insert(0, str(BASE / "tools"))
import control

STAGE = control.SYSROOT.parent
SYS = STAGE / "stage0-sysroot"
TARGET = SYS / "lib/rustlib/aarch64-unknown-linux-gnu/lib"
SOURCE = control.SOURCE / "compiler/rustc_borrowck"


def replace(path, old, new):
    text = path.read_text()
    if text.count(old) != 1:
        raise ValueError((path, old))
    path.write_text(text.replace(old, new))


def provider(work):
    copy = shutil.copytree(SOURCE, work / "provider")
    src = copy / "src"
    region = src / "region_infer"
    for name, file in [("values.rs", "values.rs"), ("region_context.rs", "live.rs")]:
        with (region / name).open("a") as out:
            out.write("\n" + (HERE / file).read_text())
    for name, scope in [
        (region / "mod.rs", "region_context"),
        (src / "lib.rs", "region_infer"),
    ]:
        with name.open("a") as out:
            out.write("\npub use " + scope + "::{begin,finish,snapshot};\n")
    path = region / "region_context.rs"
    replace(
        path,
        "        let mut scc_values =",
        """        let tick=Instant::now();
        let mode=MODE.load(Relaxed);
        assert!(mode!=0);
        SOLVES.fetch_add(1,Relaxed);
        REGIONS.fetch_add(definitions.len() as u64,Relaxed);
        let device_indices=(mode!=1).then(||placeholder_indices.clone());
        let mut scc_values =""",
    )
    replace(
        path,
        "        // Initializes the region variables",
        """        if mode!=2 {
        // Initializes the region variables""",
    )
    replace(
        path,
        "        let mut unsolved_regioncx = UnsolvedRegionInferenceContext {",
        """        }
        let mut unsolved_regioncx = UnsolvedRegionInferenceContext {""",
    )
    replace(
        path,
        "    fn propagate_constraints(&mut self) {",
        """    fn propagate_constraints(&mut self) {
        assert_ne!(MODE.load(Relaxed),2,"CPU propagation in GPU mode");
        CPU.fetch_add(1,Relaxed);""",
    )
    replace(
        path,
        "        unsolved_regioncx.propagate_constraints();",
        """        if mode!=2 { unsolved_regioncx.propagate_constraints(); }
        if let Some(indices)=device_indices {
            let device=unsolved_regioncx.inner.device_values(indices);
            if mode==3 {
                for s in unsolved_regioncx.inner.constraint_sccs.all_sccs(){
                    assert!(unsolved_regioncx.inner.scc_values.elements_contained_in(s)
                        .eq(device.elements_contained_in(s)), "mismatch in {mir_def_id:?} at {s:?}");
                }
                VERIFIED.fetch_add(1,Relaxed);
            }
            unsolved_regioncx.inner.scc_values=device;
        }
        TOTAL_NS.fetch_add(tick.elapsed().as_nanos() as u64,Relaxed);""",
    )
    return copy


def environment(work):
    libs = [
        work,
        TARGET,
        STAGE / "stage1/lib",
        STAGE / "ci-llvm/lib",
        os.environ["LD_LIBRARY_PATH"],
    ]
    return dict(os.environ, LD_LIBRARY_PATH=os.pathsep.join(map(str, libs)))


def build(work, instrument=None, *, grid_flags=(), driver_flags=(), hir=None):
    print(work, flush=True)
    copy = provider(work)
    if instrument is not None:
        instrument(copy / "src")
    if control.output(
        "git", "rev-parse", "HEAD", cwd=control.SOURCE
    ) != control.PIN or control.output(
        "git",
        "status",
        "--porcelain",
        "--",
        "compiler/rustc_borrowck",
        cwd=control.SOURCE,
    ):
        raise ValueError("borrow checker differs from pinned compiler")
    deps = tomllib.loads((copy / "Cargo.toml").read_text())["dependencies"]
    args = [
        STAGE / "stage0/bin/rustc",
        "--sysroot",
        SYS,
        "--edition=2024",
        "--cfg=bootstrap",
        "-L",
        STAGE / "stage1/lib",
        "-L",
        STAGE / "ci-llvm/lib",
        "-Copt-level=3",
        "-Ccodegen-units=32",
    ]
    env = dict(environment(work), RUSTC_BOOTSTRAP="1")
    lib = work / "liblive_borrowck.rlib"
    subprocess.run(
        [
            "nvcc",
            "-ccbin",
            "/usr/bin/g++",
            "-arch=sm_121",
            "-O3",
            "-std=c++17",
            *grid_flags,
            HERE / "grid.cu",
            "-o",
            work / "server",
        ],
        env=dict(
            os.environ, PATH="/usr/local/cuda/bin:/usr/bin:/bin", LD_LIBRARY_PATH=""
        ),
        check=True,
    )
    subprocess.run(
        [
            "g++",
            "-x",
            "c++",
            "-fPIC",
            "-O3",
            "-std=c++17",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-c",
            *grid_flags,
            HERE / "grid.cu",
            "-o",
            work / "queue.o",
        ],
        check=True,
    )
    extra = []
    if hir is not None:
        extra = hir(work, args, env)
    subprocess.run(
        [
            *args,
            *extra,
            "--crate-type=rlib",
            "--crate-name=live_borrowck",
            "-Zcrate-attr=feature(rustc_private)",
            *(v for name in deps for v in ("--extern", name.replace("-", "_"))),
            copy / "src/lib.rs",
            "-o",
            lib,
        ],
        env=env,
        check=True,
    )
    subprocess.run(
        [
            *args,
            "--extern",
            "live_borrowck=" + str(lib),
            *extra,
            *driver_flags,
            HERE / "driver.rs",
            "-L",
            work,
            f"-Clink-arg={work}/queue.o",
            "-Clink-arg=-lstdc++",
            "-Clink-arg=-lc",
            "-Clink-arg=-lgcc",
            "-o",
            work / "rustc",
        ],
        env=env,
        check=True,
    )
    print(work, flush=True)


if __name__ == "__main__":
    build(Path(tempfile.mkdtemp(dir=BASE / "runs", prefix="live-compiler-")))
