"""Measure resident export first. Stock diagnostic files are produced separately."""

import os
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-instances"))
instances = runpy.run_path(str(HERE.parent / "lexer-instances/run.py"))
lib = instances["lib"]
loans = runpy.run_path(str(HERE.parent / "lexer-loans/native.py"))
from inputs import STOCK, control, invoke, require, sha, write

KERNELS = (
    "runtimeLocals",
    "runtimeBlocks",
    "runtimeLayout",
    "runtimeEncode",
    "runtimeSeal",
)


def stock_reader(root, report):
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
            HERE.parent / "lexer-instances/read.rs",
            "-L",
            driver,
            "-L",
            llvm,
            "-o",
            tool,
        ],
        extra={"RUSTC_BOOTSTRAP": "1"},
    )
    report["reader_sha"] = sha(tool.read_bytes())
    source = root / "empty.rs"
    source.write_text("extern crate rustc_lexer;")
    env = {
        "LD_LIBRARY_PATH": ":".join(
            [str(libs), str(driver), str(llvm), os.environ.get("LD_LIBRARY_PATH", "")]
        )
    }
    for case in ("original", "edited"):
        d = root / case
        invoke(
            d,
            "import-graph",
            [
                tool,
                "--sysroot",
                control.SYSROOT,
                "--crate-type=lib",
                source,
                "--extern",
                f"rustc_lexer={d}/librustc_lexer.rlib",
                "-L",
                f"dependency={root}",
            ],
            extra=env,
        )
        invoke(
            d,
            "client-build",
            [
                STOCK,
                *lib["module"]["PROFILE"],
                HERE / "client.rs",
                "--extern",
                f"rustc_lexer={d}/librustc_lexer.rlib",
                "-L",
                f"dependency={root}",
                "-o",
                d / "client",
            ],
        )
        invoke(d, "client-output", [d / "client"])
        report[case]["output"] = sha((d / "client-output.out").read_bytes())
    require(
        report["original"]["output"] != report["edited"]["output"], "ineffective edit"
    )


def main(candidate=HERE, *, extra_kernels=KERNELS):
    before = os.sched_getaffinity(0)
    kernels = lib["module"]["KERNELS"]
    kernels.insert(kernels.index("sizeBodies"), "optimizeIterator")
    root, dep = lib["resolved"]["derive"]["setup"](
        candidate, panic="unwind", worker_subdir="shared"
    )
    trailer, report = lib["resolved"]["declarations"](root)
    for case in ("original", "edited", "mutable"):
        edit = (r"'\u{2029}'", r"'\u{202A}'") if case == "edited" else None
        row, args, _ = loans["fixture"](root, dep, trailer, case, source_edit=edit)
        report[case] = row
        for policy in lib["POLICIES"]:
            d = root / case / policy
            runs = row[policy]
            for m in ("cpu", "gpu"):
                r = runs[m] = lib["compile_one"](
                    root, d, policy, m, invalid=bool(row["code"]), extra_kernels=extra_kernels
                )
                require(r["error"] == row["code"], (case, policy, m, r))
                print(case, policy, m, r.get("warm_us"), r["output_bytes"], flush=True)
            if not row["code"]:
                require(runs["cpu"]["sha"] == runs["gpu"]["sha"], d)
        if not row["code"]:
            require(row["typed"]["gpu"]["text"] == row["resolved"]["gpu"]["text"], case)
            lib["lower"].reference(root / case, args)
        write(root / "measurements.json", report)
    os.sched_setaffinity(0, before)
    stock_reader(root, report)
    write(root / "measurements.json", report)
    if candidate == HERE:
        import parity

        parity.main(root)
    return root


if __name__ == "__main__":
    main()
