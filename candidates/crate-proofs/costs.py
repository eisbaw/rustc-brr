"""Measure CPU time represented by GPU admissions in the dual proof audit."""

import json
import os
import shutil
import statistics
import tempfile
from run import HERE, ex, instrument, build, replace

CATEGORIES = "cuda_wf cuda_marker wf_alias wf_ref wf_other trait_alias trait_other projection other".split()
# Frozen counts from the clean timed and audit runs of E-0085053f.
EXPECTED = {
    "itertools": (53836, 25199),
    "serde_core": (79833, 34603),
    "rustc_lexer": (3423, 2208),
    "serde_derive": (74193, 60240),
}


def profile(src):
    instrument(src)
    path = src / "proof.rs"
    with path.open("a") as out:
        out.write("\n" + (HERE / "costs.rs").read_text())
    path = src / "type_check/canonical.rs"
    replace(
        path,
        "self.infcx.universe(),std::time::Instant::now()))",
        "self.infcx.universe()))",
    )
    marker = """        let result: Result<(), ErrorGuaranteed> = self.fully_perform_op(
            locations,
            category,
            param_env.and(type_op::prove_predicate::ProvePredicate { predicate }),
        );"""
    replace(
        path,
        marker,
        """        let class=self.proofs.as_ref().map(|_|crate::proof::class(predicate,audit.is_some()));
        let tick=std::time::Instant::now();
"""
        + marker
        + """
        let ns=tick.elapsed().as_nanos() as u64;
        if let Some(id)=class{crate::proof::charge(id,ns);}""",
    )
    replace(
        path,
        "if let Some((edges,tests,universe,tick))=audit{",
        "if let Some((edges,tests,universe))=audit{",
    )
    replace(path, ".checked(tick.elapsed().as_nanos() as u64);", ".checked(ns);")
    replace(
        src / "proof.rs",
        "    let c = metrics();",
        "    write_costs();\n    let c = metrics();",
    )


def analyze(folder, sample):
    ex.check(sample["mode"] == "audit", folder)
    files = set(folder.glob("*.costs.json"))
    rows = []
    for r in sample["rows"]:
        path = folder / (str(r["pid"]) + ".costs.json")
        files.remove(path)
        pid, calls, ns = json.loads(path.read_text())
        ex.check(pid == r["pid"] and len(ns) == len(calls) == len(CATEGORIES), path)
        ex.check(all(type(v) is int and v >= 0 for v in ns + calls), path)
        ex.check(all(n == 0 or c for c, n in zip(calls, ns)), path)
        ex.check(
            sum(calls) == r["clauses"]
            and calls[0] == r["wf"]
            and sum(calls[:2]) == r["admitted"] == r["verified"],
            r,
        )
        ex.check(sum(ns[:2]) == r["reference_ns"], r)
        if r["name"] in EXPECTED:
            ex.check((sum(calls), sum(calls[:2])) == EXPECTED[r["name"]], r)
        rows.append(dict(name=r["name"], pid=pid, calls=calls, ns=ns))
    ex.check(
        not files
        and sum(sum(r["calls"]) for r in rows) == 353772
        and sum(sum(r["calls"][:2]) for r in rows) == 207159,
        folder,
    )
    return rows


def metrics(rows):
    ns = list(map(sum, zip(*(r["ns"] for r in rows))))
    return dict(
        ns=dict(zip(CATEGORIES, ns, strict=True)), fraction=sum(ns[:2]) / sum(ns)
    )


def main():
    os.sched_setaffinity(0, ex.POOL)
    ex.check(
        os.sched_getaffinity(0) == ex.POOL
        and not any(k.startswith("LIVE_") for k in os.environ),
        "environment",
    )
    root = ex.Path(tempfile.mkdtemp(dir=ex.BASE / "runs", prefix="proof-costs-"))
    print(root, flush=True)
    ex.save(root / "identity.json", ex.control.preflight())
    worker = root / "worker"
    worker.mkdir()
    build(
        worker,
        profile,
        grid_flags=("-DLIVE_PROOFS",),
        driver_flags=("--cfg", "live_proofs"),
    )
    ex.baseline.check_cargo_config(root)
    shutil.copytree(ex.corpus.SUITE, root / "workspace")
    hashes = {k: ex.digest(worker / k) for k in ("server", "rustc")}
    reference = ex.trial(worker, root, "stock", -1, proofs=True)
    samples = []
    for i in range(3):
        sample = ex.trial(worker, root, "audit", i, proofs=True)
        ex.check(reference["hashes"] == sample["hashes"], i)
        samples.append(analyze(root / f"{i}-audit", sample))
    ex.check(all(ex.digest(worker / k) == v for k, v in hashes.items()), "worker drift")
    summary = {}
    for name in (*EXPECTED, "workspace"):
        seq = [
            metrics([r for r in rows if name == "workspace" or r["name"] == name])
            for rows in samples
        ]
        summary[name] = dict(
            median=statistics.median(t["fraction"] for t in seq), runs=seq
        )
        print(name, summary[name]["median"])
    ex.save(root / "results.json", dict(summary=summary, workers=hashes, rows=samples))


if __name__ == "__main__":
    main()
