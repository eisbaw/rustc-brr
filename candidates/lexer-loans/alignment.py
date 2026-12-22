"""Recompute native typed masks and independent stock MIR for offline matching."""
import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent
worker = runpy.run_path(str(HERE/"native.py"))
from inputs import STOCK, invoke, require, write

lib = worker["lib"]


def capture(root, dep, trailer, case):
    d = root/case
    row, args, _ = worker["fixture"](root, dep, trailer, case)
    if case == "original":
        invoke(d, "stock-thir", [STOCK, *args, "-Zunpretty=thir-tree"])
    invoke(d, "stock-nll", [STOCK, *args, "-Znll-facts", "-Znll-facts-dir="+str(d/"facts"),
           "-Zdump-mir-dataflow=yes", "-Zdump-mir=nll|borrows" if case == "original" else "-Zdump-mir=unescape_char", "-Zmir-include-spans=yes",
           "-Zdump-mir-dir="+str(d/"nll"), "--emit=metadata", "-o", d/"stock.rmeta"],
           code=int(bool(row["code"])))
    path = d/"typed/input.qin"
    invoke(d, "mir", [root/"mir", path, d/"typed.lir"])
    for mode in ("cpu", "gpu"):
        invoke(d, mode, [root/"observer"/mode, path, d/(mode+".bin")])
    print("observed", case, flush=True)
    return row


if __name__ == "__main__":
    root, dep = lib["resolved"]["derive"]["setup"](HERE, panic="unwind", worker_subdir="observer",
                                                worker_source=HERE/"observe.cu")
    trailer, report = lib["resolved"]["declarations"](root)
    for case in worker["CASES"]:
        if case not in ("bound", "permission"):
            report[case] = capture(root, dep, trailer, case)
            write(root/"progress.json", report)
    write(root/"measurements.json", report)
    runpy.run_path(str(HERE/"compare.py"))["check"](root)
