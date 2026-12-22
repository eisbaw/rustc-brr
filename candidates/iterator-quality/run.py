"""Measure the compiler cost and linked program benefit of device register placement."""
from contextlib import ExitStack
import importlib.util
from pathlib import Path
import random
import shutil
from statistics import median
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "iterator-driver"))
from service import build_tools, cargo, clock, control, FORK, require, session, sha, write

spec = importlib.util.spec_from_file_location("iterator", cargo.ITERATOR / "run.py")
itr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(itr)


def workers(root, info):
    result = {}
    for policy, single, shared in (("base", cargo.ITERATOR, cargo.HERE), ("opt", HERE, HERE)):
        d = root / policy
        d.mkdir()
        for helper in info["tools"]:
            shutil.copy2(root / helper, d / helper)
        pair = cargo.delivery.build_workers(d, single / "worker.cu", shared / "resident.cu")
        result[policy] = dict(info, workers=pair)
        write(d / "identity.json", result[policy])
    return result


def direct(root, report):
    dep = root / "libunicode_xid.rlib"
    cost, _ = itr.invoke(root, "dep", [itr.STOCK, "--edition=2015", "--crate-name=unicode_xid",
        "--crate-type=lib", "-O", "-Cpanic=abort", "-Cembed-bitcode=no", "--cfg",
        'feature="default"', itr.unicode_source("unicode-xid", "0.2.6"), "-o", dep])
    report.update(dependency=sha(dep.read_bytes()), dependency_us=cost)
    for case in ("original", "edited", "bound", "loan"):
        stock = root / case / "lexer"
        row = report[case] = itr.prepare(stock, case, dep)
        error = {"bound": 95, "loan": 499}.get(case, 0)
        for policy in ("base", "opt"):
            folder = root / policy / "single"
            d = root / policy / case / "lexer"
            d.mkdir(parents=True)
            for name in (["QIN5.qin"] if error else ["QIN5.qin", "stock-run.out", "stock-runtime-0.out"]):
                shutil.copyfile(stock / name, d / name)
            pair = row[policy] = {}
            for mode in ("gpu", "cpu"):
                sample = pair[mode] = itr.tokens.compile_graph(
                    folder, d, mode, error=error, repeats=1 if error else 9, bodies=itr.BODIES)
                if case == "loan":
                    require(sample["E0499"] == row["E0499"], sample)
                elif case == "bound":
                    require(sample["owner"] == 63, sample)
                else:
                    sample["client"] = itr.execute(d, mode, dep)
            if error:
                continue
            require(pair["cpu"]["sha"] == pair["gpu"]["sha"], "different native code")
            if case == "original":
                kernels = itr.tokens.KERNELS.copy()
                if policy == "opt":
                    kernels.insert(kernels.index("select") + 1, "optimize")
                pair["device"] = itr.tokens.native.profile(folder, d, pair["gpu"], kernels)
        if not error:
            require(row["opt"]["gpu"]["sha"] != row["base"]["gpu"]["sha"], "unchanged code")
        write(root / "progress.json", report)
    require(report["original"]["stock"]["tokens"] > report["edited"]["stock"]["tokens"],
            "closure edit had no effect")


def delivery(root, config, identities, report):
    config = dict(config, project=root / "project")
    sessions = report["sessions"] = {}
    groups = report["groups"] = []
    rng = random.Random(106)
    with ExitStack() as stack:
        policies = {"stock": (root, "stock", config)}
        for label, policy, mode in (("base", "base", "gpu"), ("opt", "opt", "gpu"),
                                    ("cpu", "opt", "cpu")):
            folder = root / policy
            record = sessions[label] = {}
            start = clock()
            driver = stack.enter_context(session(folder, mode, config, identities[policy], record))
            first = cargo.build(folder, driver.config, mode, "first-" + label)
            record.update(first=first, through_cargo_ns=first["end_ns"] - start)
            policies[label] = (folder, mode, driver.config)
        for i in range(4):
            rows = {}
            for label in rng.sample(list(policies), len(policies)):
                folder, mode, cfg = policies[label]
                rows[label] = cargo.build(folder, cfg, mode, f"{i}-{label}",
                                          probe=i == 1, measure=i > 0)
            require(len({rows[k]["image"] for k in sessions}) == 1, "input drift")
            for key in ("normalized", "text"):
                require(rows["opt"][key] == rows["cpu"][key] != rows["base"][key], key)
            groups.append(rows)
            write(root / "progress.json", report)
        for label in ("base", "stock"):
            ratios = [r["opt"]["runtime_median_ns"] / r[label]["runtime_median_ns"]
                      for r in groups[1:]]
            report["runtime_vs_" + label] = ratios
            print("runtime vs", label, ratios, median(ratios))
        cargo.edit_path(root / "opt", policies["opt"][2], report, groups[1]["opt"]["text"])


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="iterator-quality-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    config = cargo.setup(root)
    info.update(tools=build_tools(root), baseline=config, command=cargo.BUILD)
    identities = workers(root, info)
    report = {}
    direct(root, report)
    delivery(root, config, identities, report)
    write(root / "results.json", report)


if __name__ == "__main__":
    main()
