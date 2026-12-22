"""One resident code + IR experiment, followed by isolated upstream imports."""

import json
import os
from pathlib import Path
import runpy
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-library"))
lib = runpy.run_path(str(HERE.parent / "lexer-library/run.py"))
from inputs import STOCK, control, invoke, require, sha, write
import payload
from validate import analyze

EXTRA = ("exportBodies", "exportIndex", "exportBytes", "bindExport")


def request(root, d, policy, mode):
    row = lib["compile_one"](root, d, policy, mode, extra_kernels=EXTRA)
    path = d / (mode + ".o")
    data = path.rename(d / (mode + ".lix")).read_bytes()
    start = time.monotonic_ns()
    elf, types, strings, bodies = payload.decode(data)
    path.write_bytes(elf)
    row.update(
        decode_us=(time.monotonic_ns() - start) / 1000,
        packet=row["sha"],
        sha=sha(elf),
        elf_bytes=len(elf),
        types=len(types),
        allocations=len(strings),
        templates=len(bodies),
    )
    return row


def inspect(root, report):
    sysroot = control.SYSROOT.parent
    stage0 = sysroot / "stage0-sysroot"
    libs = stage0 / "lib/rustlib/aarch64-unknown-linux-gnu/lib"
    driver = sysroot / "stage1/lib"
    llvm = sysroot / "ci-llvm/lib"
    tool = root / "inspect"
    invoke(
        root,
        "build-reader",
        [
            sysroot / "stage0/bin/rustc",
            "--sysroot",
            stage0,
            "--edition=2024",
            HERE / "read.rs",
            "-L",
            driver,
            "-L",
            llvm,
            "-o",
            tool,
        ],
        extra={"RUSTC_BOOTSTRAP": "1"},
    )
    env = {
        "LD_LIBRARY_PATH": ":".join(
            [str(libs), str(driver), str(llvm), os.environ.get("LD_LIBRARY_PATH", "")]
        )
    }
    source = root / "empty.rs"
    source.write_text("extern crate rustc_lexer;")
    report["import_reader"] = sha(tool.read_bytes())
    for name in ("stock", "typed", "resolved"):
        for tag in ("link", "metadata"):
            folder = (
                root / ("stock" if tag == "link" else "metadata")
                if name == "stock"
                else root / name / "lexer" / tag
            )
            artifact = folder / (
                "librustc_lexer.rlib" if tag == "link" else "librustc_lexer.rmeta"
            )
            invoke(
                folder,
                "import-graph",
                [
                    tool,
                    "--sysroot",
                    control.SYSROOT,
                    "--crate-type=lib",
                    source,
                    "--extern",
                    f"rustc_lexer={artifact}",
                    "-L",
                    f"dependency={root}",
                ],
                extra=env,
            )


def main():
    before = os.sched_getaffinity(0)
    kernels = lib["module"]["KERNELS"]
    kernels.insert(kernels.index("sizeBodies"), "optimizeIterator")
    root, dep = lib["resolved"]["derive"]["setup"](
        HERE, panic="unwind", worker_subdir="shared"
    )
    trailer, report = lib["resolved"]["declarations"](root)
    lib["direct"](root, dep, trailer, report, compile_request=request)
    os.sched_setaffinity(0, before)
    args = lib["itr"].source(root / "standalone", "original", dep)
    args[args.index("-Cpanic=abort")] = "-Cpanic=unwind"
    args[-1] = "--crate-type=rlib"
    report["standalone"] = lib["pub"]["emit"](
        root / "metadata", args, "metadata", {}, compiler=STOCK
    )
    write(root / "results.json", report)
    inspect(root, report)
    write(root / "results.json", report)
    detail = runpy.run_path(str(HERE / "instances.py"))["run"](root)
    report["instances"] = {k: detail[k] for k in ("directory", "summary")}
    print(report["instances"], flush=True)
    write(root / "results.json", report)
    print(analyze(root), flush=True)


if __name__ == "__main__":
    main()
