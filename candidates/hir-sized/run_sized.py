"""Feed positive HIR sizedness obligations to the existing crate-wide CUDA prover."""

from functools import partial
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "hir-declarations"))
import run_declarations as d  # noqa: E402
from run_declarations import ex, h, s, replace  # noqa: E402


def extend(path):
    d.extend(path)
    with path.open("a") as out:
        out.write("\n" + (HERE / "sized.rs").read_text())
    replace(
        path, "    declaration: bool,", "    sizes: SizeStats,\n    declaration: bool,"
    )
    replace(
        path,
        "            declaration,\n            batch:",
        "            sizes: SizeStats::default(),\n            declaration,\n            batch:",
    )
    replace(
        path,
        "        if wf {\n            self.stats[1] += 1;",
        """        let size_goal = matches!(o.predicate.kind().no_bound_vars(),
            Some(ty::PredicateKind::Clause(ty::ClauseKind::Trait(tr))) if marker(infcx.tcx,tr).is_some());
        if wf || size_goal {
            self.stats[1] += u64::from(wf);""",
    )
    replace(
        path,
        "(!self.declaration || no_declaration_effects(resolved))",
        "(!wf || !self.declaration || no_declaration_effects(resolved))",
    )
    replace(
        path,
        "                self.env = Some(goal.param_env);",
        """                self.env = Some(goal.param_env);
                self.sizes.attempts += u64::from(size_goal);""",
    )
    replace(
        path,
        "                    let facts=Effects::collect(infcx,resolved,self.batch.audit());",
        """                    let facts = if wf {
                        Effects::collect(infcx,resolved,self.batch.audit())
                    } else {
                        // Checking whether a reference is Sized does not
                        // impose the outlives facts of its WF predicate.
                        self.sizes.record(self.batch.jobs.last().unwrap());
                        Effects {outlives: SmallVec::new(), before:self.batch.audit().then(||sizes(infcx))}
                    };""",
    )
    replace(
        path,
        "            self.batch.checked(ns);",
        """            if size_goal {
                self.sizes.checked += 1;
                self.sizes.ns += ns;
            }
            self.batch.checked(ns);""",
    )
    replace(
        path,
        "        if self.declaration {\n            let b=self.batch.counts;",
        """        self.sizes.enqueue(self.declaration);
        if self.declaration {
            let b=self.batch.counts;""",
    )
    replace(
        path,
        "[1,eval,wf,b[1],b[3],b[5],b[6],wf_ns,total_ns]",
        "[1,eval,wf,b[2],b[3],b[5]-self.sizes.checked,b[6]-self.sizes.ns,wf_ns,total_ns]",
    )
    replace(
        path,
        "    write_declarations();",
        "    write_sizes();\n    write_declarations();",
    )


def compile_worker(work):
    s.compile_worker(work, provider=partial(d.providers, extension=extend))


KEYS = "attempts admitted meta composite checked ns declarations declaration_ns declaration_checked".split()


def validate(file, fields, mode, state, name):
    values = json.loads(file.with_suffix(".sizes").read_text())
    ex.check(all(type(n) is int and n >= 0 for n in values), file)
    a = fields["sizes"] = dict(zip(KEYS, values, strict=True))
    d.validate(file, fields, mode, state, name, sizes=a)
    q = fields["selection"]
    decl = fields["declarations"]
    extra = fields.get("bounds", {})
    audit = mode == "audit"
    n = a["admitted"]
    ex.check(
        max(a["meta"], a["composite"], a["declarations"]) <= n <= a["attempts"]
        and q["marker"] + a["composite"] <= n
        and a["checked"] == (n if audit else 0)
        and a["declaration_checked"] == (a["declarations"] if audit else 0)
        and bool(a["ns"]) == bool(a["checked"])
        and bool(a["declaration_ns"]) == bool(a["declaration_checked"])
        and a["declaration_ns"] <= a["ns"]
        and bool(a["ns"] - a["declaration_ns"])
        == bool(a["checked"] - a["declaration_checked"])
        and bool(q["covered_ns"] - a["ns"] - extra.get("ns", 0))
        == (audit and bool(q["proved_wf"]))
        and decl["checked"] <= q["checked"] - a["checked"] - extra.get("checked", 0)
        and decl["covered_ns"] <= q["covered_ns"] - a["ns"] - extra.get("ns", 0)
        and decl["wf"] + a["declarations"] <= decl["evaluations"]
        and q["wf"] - decl["wf"] + n - a["declarations"]
        <= q["evaluations"] - decl["evaluations"]
        and decl["wf_ns"] + a["declaration_ns"] <= decl["total_ns"],
        a,
    )


def coverage(sample):
    return d.coverage(sample), sorted(
        (
            r["name"],
            *[
                r["sizes"][k]
                for k in ("attempts", "admitted", "meta", "composite", "declarations")
            ],
        )
        for r in sample["rows"]
    )


def size_coverage(sample):
    rows = sample["rows"]
    total = sum(r["sizes"]["admitted"] for r in rows)
    meta = sum(r["sizes"]["meta"] for r in rows)
    required = {}
    for name in ("serde_core", "itertools"):
        (row,) = [r for r in rows if r["name"] == name]
        required[name] = row["sizes"]["admitted"]
    return dict(
        sized=total - meta,
        meta_sized=meta,
        required=required,
        marker_threshold_met=total >= 1000
        and 0 < meta < total
        and min(required.values()) > 0,
    )


def report(sample):
    d.report(sample)
    rows = sample["rows"]
    sizes = {k: sum(r["sizes"][k] for r in rows) for k in KEYS}
    print("sizes", sizes, flush=True)
    print("marker coverage", size_coverage(sample), flush=True)
    for name in ("serde_core", "itertools", "syn", "serde_derive"):
        (row,) = [r for r in rows if r["name"] == name]
        print(name, row["sizes"], row["selection"], flush=True)
    print(
        "selection",
        {k: sum(r["selection"][k] for r in rows) for k in s.FIELDS},
        flush=True,
    )


def verify(root, *, validator=validate, inventory=coverage):
    # Reconstruct the counters before any positive coverage claim. The
    # shared harness's coverage_threshold_met concerns HIR reborrows.
    d.compare(root)
    baseline = None
    for i, mode in [
        (-1, "audit"),
        *((g, m) for g in range(6) for m in ("cpu", "hir", "gpu")),
    ]:
        path = root / f"{i}-{mode}"
        sample = json.loads((path / "sample.json").read_text())
        state = {"groups": 0}
        rows = ex.logs(path, mode, state, proofs=validator)
        ex.check(
            sample["mode"] == mode
            and sample["group"] == i
            and rows == sample["rows"]
            and state["groups"] == sample["groups"],
            path,
        )
        if mode != "cpu":
            ex.check(
                (path / "completion.txt").read_text() == f"done {state['groups']}\n",
                path,
            )
        decision = size_coverage(sample)
        observed = (inventory(sample), decision)
        if baseline is None:
            baseline = observed
        ex.check(observed == baseline, "trait coverage drift")
    print("marker decision", decision, flush=True)
    ex.check(decision["marker_threshold_met"], decision)
    return decision


if __name__ == "__main__" and len(sys.argv) == 2:
    verify(Path(sys.argv[1]))
elif __name__ == "__main__":
    h.main(
        compiler=compile_worker,
        check=validate,
        prefix="hir-sized-",
        extra_coverage=coverage,
        report=report,
        verify_products=verify,
    )
