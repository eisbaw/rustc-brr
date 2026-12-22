"""Compile the original and the borrow edits from fresh declarations on both schedules."""

from pathlib import Path
import runpy
import sys
import json
from statistics import median

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
reference = runpy.run_path(str(HERE.parent / "lexer-loans/alignment.py"))
worker = reference["worker"]
lib = worker["lib"]
from inputs import STOCK, require, invoke, write, sha
import events


def compile_one(root, d, mode, typed, error, enabled, repeat):
    tag = mode if enabled else mode + "-base"
    obj = d / (tag + ".o")
    qin = d / "input.qin"
    cmd = [
        root / "shared" / mode,
        *(["--typed"] if typed else []),
        qin,
        obj,
        str(repeat),
    ]
    us, _ = invoke(
        d,
        tag,
        cmd,
        code=int(bool(error)),
        extra={"LEXER_PLACES": "on" if enabled else "off"},
    )
    result = json.loads((d / (tag + ".out")).read_text())
    require(
        result["error"] == error
        and result["upload_bytes"] == qin.stat().st_size
        and obj.exists() != bool(error)
        and bool(result["events"]) == enabled,
        tag,
    )
    result["wall_us"] = us
    result["median_us"] = median(result["samples_us"][1:] or result["samples_us"])
    if not error:
        result["sha"] = sha(obj.read_bytes())
        invoke(
            d,
            tag + "-text",
            [
                "objcopy",
                "-O",
                "binary",
                "--only-section=.text",
                obj,
                d / (tag + ".bin"),
            ],
        )
        result["text"] = sha((d / (tag + ".bin")).read_bytes())
    path = Path(str(obj) + ".lpl")
    require(path.exists() == enabled, tag)
    if enabled:
        result.update(table=sha(path.read_bytes()), table_bytes=path.stat().st_size)
    return result


def trace(root, folder, typed, run):
    cmd = [
        root / "shared/gpu",
        *(["--typed"] if typed else []),
        folder / "input.qin",
        folder / "trace.o",
        "1",
    ]
    invoke(
        folder,
        "trace",
        [
            "nsys",
            "profile",
            "--sample=none",
            "--trace=cuda",
            "--cpuctxsw=none",
            "--export=sqlite",
            "-o",
            folder / "device",
            *cmd,
        ],
    )
    require(
        (folder / "trace.o").read_bytes() == (folder / "gpu.o").read_bytes(), folder
    )
    events.compare(
        events.table(folder / "trace.o.lpl"), events.table(folder / "gpu.o.lpl")
    )
    kernels = list(lib["module"]["KERNELS"])
    kernels.insert(kernels.index("sizeBodies"), "optimizeIterator")
    if not typed:
        kernels[:3] = [
            "mirrorSites",
            "loadSchema",
            "signatures",
            "inferOwners",
            "publishAdjustments",
            "propagateErrors",
            "lowerBodies",
        ]
    kernels += ["exportLibrary", "placesIndex", "placeEvents", "placeLoans"]
    return lib["lower"].check_profile(
        folder, folder / "input.qin", run["terminal_bytes"], kernels
    )


def main():
    root, dep = lib["resolved"]["derive"]["setup"](
        HERE, panic="unwind", worker_subdir="shared"
    )
    trailer, report = lib["resolved"]["declarations"](root)
    for case, (_, error) in worker["CASES"].items():
        if case in ("bound", "permission"):
            continue
        d = root / case
        row, args, _ = worker["fixture"](root, dep, trailer, case)
        report[case] = row
        for policy in lib["POLICIES"]:
            folder = d / policy
            runs = row[policy]
            for mode in ("cpu", "gpu"):
                for on in (False, True):
                    tag = mode if on else mode + "-base"
                    runs[tag] = compile_one(
                        root,
                        folder,
                        mode,
                        policy == "typed",
                        error,
                        on,
                        12 if case == "original" else 1,
                    )
            if not error:
                require(
                    len(
                        {
                            runs[tag]["sha"]
                            for tag in ("cpu", "gpu", "cpu-base", "gpu-base")
                        }
                    )
                    == 1,
                    folder,
                )
            if case == "original":
                runs["trace"] = trace(root, folder, policy == "typed", runs["gpu"])
            print(case, policy, runs["gpu"]["median_us"], flush=True)
        if not error:
            require(row["typed"]["gpu"]["text"] == row["resolved"]["gpu"]["text"], case)
        if case == "original":
            invoke(d, "stock-thir", [STOCK, *args, "-Zunpretty=thir-tree"])
        invoke(
            d,
            "stock-nll",
            [
                STOCK,
                *args,
                "-Znll-facts",
                "-Znll-facts-dir=" + str(d / "facts"),
                "-Zdump-mir-dataflow=yes",
                "-Zdump-mir=nll|borrows"
                if case == "original"
                else "-Zdump-mir=unescape_char",
                "-Zmir-include-spans=yes",
                "-Zdump-mir-dir=" + str(d / "nll"),
                "--emit=metadata",
                "-o",
                d / "stock.rmeta",
            ],
            code=int(bool(error)),
        )
        write(root / "measurements.json", report)
    import mapping

    mapping.check(root)


if __name__ == "__main__":
    main()
