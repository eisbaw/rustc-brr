"""Run from a verified graph-bulk checkout with its original workers and cache."""

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
from types import SimpleNamespace

BASE = Path.cwd()
sys.path.insert(0, str(BASE / "candidates/graph-bulk"))
bulk = SimpleNamespace(**runpy.run_path(str(BASE / "candidates/graph-bulk/run.py")))
check = bulk.critical.check

PIN = "c7b844e03c5c06749c4864e0dc4c595a8dcb7726"
LEX = "rustc_lexer"


def read(p):
    return json.loads(p.read_bytes())


def cut(exp, fault, expected):
    """Withdraw a dependency inside CUDA with Cargo still expecting the product."""
    g = exp.g
    label = "gpu-fault-" + fault
    folder = exp.root / "attempts" / label
    target = exp.root / "targets" / label
    folder.mkdir()
    check(not target.exists(), label)
    ident = next(exp.ids)
    with exp.worker(label, label, 1) as srv:
        env = g.environment(exp.report, srv, folder, target, "resolved", 2, ident)
        with g.subject(srv, 2, ident):
            proc = subprocess.run(
                exp.report["command"],
                cwd=exp.root / "project",
                env=env,
                capture_output=True,
                timeout=90,
            )
        (folder / "cargo.err").write_bytes(proc.stderr)
        (folder / "cargo.out").write_bytes(proc.stdout)
        check(proc.returncode == 101, (proc.returncode, proc.stderr[-500:]))
    result = read(folder / "worker.out")
    nonce = result["cohort"]["nonce"]
    markers = [
        g.worker.fields(line)
        for line in (srv.path / "stderr").read_text().splitlines()
        if line.startswith("lexer_fault ")
    ]
    (event,) = [
        g.worker.fields(line)
        for line in srv.log.read_text().splitlines()
        if line.startswith("library ")
    ]
    check(
        len(markers) == 1
        and markers[0]["name"] == fault
        and int(markers[0]["nonce"]) == nonce == int(event["nonce"])
        and event["tag"] == label
        and int(event["status"]) != 0,
        event,
    )
    check(result["error"] == expected and result["output_bytes"] == 0, result)
    check(f"retained graph={ident} role=0 " not in srv.log.read_text(), label)
    artifacts = {
        e["target"]["name"]
        for e in map(json.loads, proc.stdout.splitlines())
        if e["reason"] == "compiler-artifact"
    }
    check(
        artifacts == {g.BIAS, g.XID}
        and not any(
            (folder / f).exists()
            for f in ("native.o", "compiler.json", "rustc_lexer.json")
        )
        and not (target / "release/compiler").exists()
        and not list((target / "release/deps").glob("librustc_lexer*")),
        label,
    )
    return dict(
        nonce=nonce,
        code=proc.returncode,
        error=result["error"],
        artifacts=sorted(artifacts),
    )


def host(exp):
    path = exp.root / "cpu-events"
    path.mkdir()
    tag = "profile-gpu-dataflow"
    with exp.worker(bulk.GPU, tag, 1) as srv:
        srv.native_env["RUSTFLAGS"] = (
            f"-Zself-profile={path} -Zself-profile-events=default"
        )
        row = exp.trial(bulk.GPU, tag, 1, srv, audit=True)
    exp.g.write(path / "receipt.json", row)
    crox = Path(os.environ["LEXER_CACHE"]) / "measureme/target/release/crox"
    subprocess.run(
        [crox, "--dir", path, "--minimum-duration", "0"], cwd=path, check=True
    )
    events = read(path / "chrome_profiler.json")
    (target,) = row["targets"]
    info = {}
    for unit, record in target["units"].items():
        (start,) = record["starts"]
        pid = start["pid"]
        # A preloaded child calls rustc_driver directly. crox can omit the
        # process_name metadata event. Bind to the actual child and its file.
        (raw,) = path.glob(f"{unit}-*.mm_profdata")
        check(int(raw.stem.rsplit("-", 1)[1]) == pid, (raw, pid))
        names = [
            e["args"]["name"]
            for e in events
            if e["pid"] == pid and e["name"] == "process_name"
        ]
        counts = Counter(
            e["name"] for e in events if e["pid"] == pid and e["ph"] == "X"
        )
        print(unit, pid, names, len(counts), [k for k in counts if "llvm" in k.lower()])
        check(
            names in ([], [unit])
            and counts
            and not any(k.startswith("LLVM_") for k in counts),
            unit,
        )
        if unit == LEX:
            check(
                not {
                    "mir_borrowck",
                    "typeck_root",
                    "mir_built",
                    "thir_body",
                }.intersection(counts),
                unit,
            )
        info[unit] = dict(pid=pid, counts=counts)
    return info


def main():
    os.sched_setaffinity(0, bulk.session.POOL)
    check(os.sched_getaffinity(0) == bulk.session.POOL, "CPU pool")
    check(
        subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == PIN,
        "wrong checkout",
    )
    exp = bulk.Bulk()
    root, g, r = exp.root, exp.g, exp.report
    r["driver"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    r["selector"] = "graph-activity"
    r["host_events"] = host(exp)
    g.write(root / "profile.json", r["host_events"])
    r["rejected"] = {}
    for fault, code in (("missing", 476), ("late", 431)):
        r["rejected"][fault] = cut(exp, fault, code)
        print(fault, r["rejected"][fault])
    g.write(root / "rejected.json", r["rejected"])
    r["traces"] = {}
    for width in (1, 8):
        groups = r[f"warm-{width}"] = []
        for i in range(5):
            group = {}
            modes = ("stock", bulk.CPU, bulk.GPU)
            for mode in modes if i % 2 else modes[::-1]:
                label = f"warm-{width}-{i}-{mode}"
                with exp.worker(mode, label, width) as srv:
                    exp.trial(mode, "prime-" + label, width, srv, first=True)
                    before = bulk.session.pressure()
                    s = exp.trial(mode, label, width, srv, first=False)
                    s.update(before=before, after=bulk.session.pressure())
                group[mode] = s
            g.parity(
                [t for m, s in group.items() if m != "stock" for t in s["targets"]]
            )
            for m, s in group.items():
                if m != "stock":
                    s["rescheduled"] = bulk.critical.schedule(s)
            groups.append(group)
            print(width, i, {k: v["through_cargo_ns"] / 1e6 for k, v in group.items()})
        r[f"warm-{width}-summary"] = bulk.critical.summary(groups[1:])
        key = f"{width}-{bulk.GPU}"
        trace = r["traces"][key] = exp.trace(width, bulk.GPU)
        print(key, trace["metrics"]["kernel_union_ns"])
        g.write(root / f"width-{width}.json", r)
    check(
        exp.checkout() == r["checkout"] and exp.tools() == r["tools"], "changed inputs"
    )
    g.write(root / "results.json", r)
    print(root / "results.json")


if __name__ == "__main__":
    main()
