"""One resident compilation per policy, with independent execution and trace checks."""
from pathlib import Path
import re
import sqlite3
from statistics import median
import sys
import tempfile

from inputs import HERE, Image, control, FLAGS, invoke, project, require, sha, STOCK, write
from compare import compare
sys.path.insert(0, str(HERE.parent / "whole-instances"))
from probe import patch

CASES = ("original", "renamed", "move", "reborrow", "decoy", "lexer")


def build(root):
    worker = root / "worker"
    invoke(root, "build", ["/usr/local/cuda/bin/nvcc", "-ccbin", "/usr/bin/g++", "-arch=sm_121",
           "-O2", "-std=c++17", HERE / "worker.cu", "-o", worker],
           extra={"PATH": "/usr/local/cuda/bin:/usr/bin:/bin"})
    return worker


def caller(folder, tag, obj=None):
    if obj:
        invoke(folder, tag + "-symbols", ["nm", "-g", obj])
        symbols = (folder / (tag + "-symbols.out")).read_text()
        expected = set(re.findall(r"fn (agg_\w+)\(", (folder / "caller.rs").read_text()))
        require(len(expected) == 8 and set(re.findall(r" T (\S+)", symbols)) == expected
                and " U " not in symbols, symbols)
        extra = [f"-Clink-arg={obj}"]
    else:
        extra = ["--cfg", "pristine"]
    path = folder / ("exe-" + tag)
    invoke(folder, tag + "-link", [STOCK, *FLAGS, folder / "caller.rs", *extra, "-o", path])
    invoke(folder, tag + "-execute", [path])
    result = (folder / (tag + "-execute.out")).read_bytes()
    require(result == (folder.parent / "original/stock-execute.out").read_bytes()
            and len(result.splitlines()) == 60, (folder, tag))
    if folder.name == "original" and tag == "resolved-gpu":
        bad = folder / "exe-mutant"
        offset = patch(path, bad, "agg_nth_char", trap=False)
        invoke(folder, "mutant", [bad])
        changed = (folder / "mutant.out").read_bytes().splitlines()
        stock = result.splitlines()
        require(len(changed) == len(stock) and changed != stock, "missed incorrect native result")
        # A forced zero result can change only the five lookahead columns.
        for expected, actual in zip(stock, changed, strict=True):
            if expected != actual:
                e, a = expected.split(), actual.split()
                require(len(e) == 10 and a == e[:4] + [b"0"] * 5 + e[-1:], (e, a))
        write(folder / "mutation.json", dict(symbol="agg_nth_char", offset=offset,
              changed_rows=sum(a != b for a, b in zip(stock, changed, strict=True))))
    return sha(result)


def profile(folder, tag, cmd, expected_bytes):
    out = folder / (tag + "-trace.o")
    invoke(folder, tag + "-trace", ["nsys", "profile", "--trace=cuda", "--sample=none",
           "--cpuctxsw=none", "--export=sqlite", "-o", folder / tag, *cmd, out])
    require(out.read_bytes() == (folder / (tag + ".o")).read_bytes(), "trace ELF changed")
    with sqlite3.connect(folder / (tag + ".sqlite")) as db:
        ops = db.execute("""
            SELECT value,gridX,blockX,k.start,k.end,k.contextId,k.streamId,k.correlationId
            FROM CUPTI_ACTIVITY_KIND_KERNEL k JOIN StringIds ON shortName=id ORDER BY k.start""").fetchall()
        copies = db.execute("""
            SELECT copyKind,bytes,start,end FROM CUPTI_ACTIVITY_KIND_MEMCPY ORDER BY start""").fetchall()
        api = db.execute("""
            SELECT value,start,end,correlationId FROM CUPTI_ACTIVITY_KIND_RUNTIME
            JOIN StringIds ON nameId=id ORDER BY start""").fetchall()
    require(len(copies) == 1 and copies[0][:2] == (1, expected_bytes)
            and copies[0][3] <= ops[0][3], copies)
    require([k[0] for k in ops] == ["signatures", "lower_bodies", "check_places", "sizes",
            "layout_module", "encode_module", "publish"] and len({k[5:7] for k in ops}) == 1, ops)
    sync, = [r for r in api if "Synchronize" in r[0]]
    launch, = [r for r in api if r[3] == ops[-1][7]]
    require(launch[2] <= sync[1], "early synchronization")
    return dict(kernels=ops, copies=copies, api=api,
                report=sha((folder / (tag + ".nsys-rep")).read_bytes()))


def check_rows(folder, log, report, image, mode):
    lines = log.splitlines()
    rows = [s for s in lines if s.startswith("body ")]
    errors = [s for s in rows if " error=E0000 " not in s]
    require(len(rows) == len(image.bodies), (folder, len(rows), len(image.bodies)))
    roots = {b[2] for b in image.bodies}
    require({int(row.split()[1]) for row in rows} == {b[0] for b in image.bodies}, rows[:2])
    if folder.name == "lexer":
        require(errors and len(roots) == 67 and len(rows) == 74, (len(errors), len(roots)))
    elif "error" in report:
        error, start, end = report["error"]
        offset, = [f[0] for f in image.files if image.text(f[2]).endswith("cursor.rs")]
        require(len(errors) == 1 and f"error={error} " in errors[0] and
                f"lo={offset+start} hi={offset+end} " in errors[0], (report["error"], errors))
    else:
        require(not errors, errors[:2])
    result = dict(bodies=len(rows), roots=len(roots), rejected=len(errors), first=errors[:1],
                  accepted=[s for s in rows if " error=E0000 " in s])
    if mode == "gpu":
        samples = [tuple(map(int, row.split()[1:])) for row in lines if row.startswith("root_ns ")]
        require(len(samples) == len(roots) and {i for i, _, _ in samples} == roots and
                all(0 < a < b for _, a, b in samples), samples[:5])
        result["peak_roots"] = max(sum(c <= a < d for _, c, d in samples) for _, a, _ in samples)
    if not errors:
        result["stock"] = compare(folder, lines)
    cold, *warm = map(float, re.findall(r"^region_us ([\d.]+)", log, re.M))
    require(len(warm) == 5, warm)
    result["warm_us"] = median(warm)
    result["first_us"] = cold
    facts = [s for s in lines if s.startswith(("fact ", "body ", "mir "))]
    result["facts"] = sha("\n".join(facts).encode())
    return result


def compile_pair(folder, worker, report, typed):
    image = Image(folder / "DECLS.qin")
    inputs = [folder / "DECLS.qin", folder / "TYPED.qin" if typed else "-"]
    policies = ["DECLS", "TYPED"] if typed else ["DECLS"]
    expected = 3 if folder.name == "lexer" or "error" in report else 0
    pair = {}
    for mode in ("cpu", "gpu"):
        tag = ("typed-" if typed else "resolved-") + mode
        cmd = [worker, mode, *inputs]
        obj = folder / (tag + ".o")
        diagnostic = folder / (tag + "-diagnostic.o")
        wall, _ = invoke(folder, tag, [*cmd, obj], code=expected)
        invoke(folder, tag + "-diagnostic", [*cmd, diagnostic, "diagnostic"], code=expected)
        log = (folder / (tag + "-diagnostic.out")).read_text()
        row = check_rows(folder, log, report, image, mode)
        row["worker_us"] = wall
        cold = (folder / (tag + ".out")).read_text()
        row["setup_us"] = float(re.search(r"setup_us ([\d.]+)", cold)[1])
        row["region_us"] = float(re.search(r"region_us ([\d.]+)", cold)[1])
        row["pack_us"] = sum(report[p]["prepare_us"] for p in policies)
        row["process_sum_us"] = wall + sum(report[p]["process_us"] for p in policies)
        if expected:
            require(not obj.exists() and not diagnostic.exists(), "published on refusal")
        else:
            require(obj.read_bytes() == diagnostic.read_bytes(), "diagnostics changed output")
            row["elf"] = sha(obj.read_bytes())
            row["execution"] = caller(folder, tag, obj)
            if folder.name == "original" and mode == "gpu":
                row["device"] = profile(folder, tag, cmd, sum(report[p]["bytes"] for p in policies))
        pair[mode] = row
    for key in ("facts", "elf", "execution"):
        require(pair["cpu"].get(key) == pair["gpu"].get(key), (tag, key))
    return pair


def screen(root, worker):
    results = {}
    for name in CASES:
        folder = root / name
        folder.mkdir()
        report = project(folder)
        if name == "original":
            report["execution"] = caller(folder, "stock")
        for policy in ("resolved", "typed"):
            if policy == "typed" and "host_error" in report["TYPED"]:
                continue
            report[policy] = compile_pair(folder, worker, report, policy == "typed")
            row = report[policy]["gpu"]
            print(name, policy, row["rejected"], row["first"], row["peak_roots"], row["warm_us"])
        if name in ("original", "renamed"):
            for key in ("facts", "elf", "execution"):
                require(report["resolved"]["gpu"][key] == report["typed"]["gpu"][key], (name, key))
        results[name] = report
        write(root / "results.json", results)


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(control.CANDIDATE_RUSTC, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="borrowed-aggregates-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    worker = build(root)
    info["worker"] = sha(worker.read_bytes())
    write(root / "identity.json", info)
    screen(root, worker)


if __name__ == "__main__":
    main()
