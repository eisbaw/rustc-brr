"""Prove generic and associated-type HIR obligations in the existing crate batch."""

from functools import partial
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "hir-sized"))
import run_sized as base  # noqa: E402
from run_sized import ex, h, s, d, replace  # noqa: E402

KEYS = "direct projected_wf projected_trait lifetime declaration checked direct_ns wf_ns trait_ns declaration_ns attempts facts implied".split()


def extend(path):
    base.extend(path)
    with path.open("a") as out:
        out.write("\n" + (HERE / "rules.rs").read_text())
    replace(
        path, "    sizes: SizeStats,", "    rules: Rules<'tcx>,\n    sizes: SizeStats,"
    )
    replace(
        path,
        "            sizes: SizeStats::default(),",
        "            rules: Rules::new(),\n            sizes: SizeStats::default(),",
    )
    src = path.read_text()
    begin = src.index("        if wf || size_goal {")
    end = src.index(
        "        if !self.batch.audit() {\n            return original();", begin
    )
    replace(path, src[begin:end], (HERE / "route.rs").read_text())
    replace(
        path,
        "            if size_goal {\n                self.sizes.checked",
        """            if let Some(k) = rule {
                self.rules.checked(k,ns,self.declaration);
                return result;
            }
            if size_goal {
                self.sizes.checked""",
    )
    replace(
        path,
        "        self.sizes.enqueue(self.declaration);",
        """        if !self.rules.batch.jobs.is_empty(){
            self.stats[5]+=self.rules.batch.words.len() as u64;
        }
        self.rules.enqueue();
        self.sizes.enqueue(self.declaration);""",
    )
    replace(path, "    write_sizes();", "    write_rules();\n    write_sizes();")
    # Bogus receiver, wrong lifetime and missing associated bound.
    replace(
        path,
        "    let count = b.jobs.len();",
        """    if b.jobs[..real].iter().any(|j|j[4]==BOUND) {
        for q in [&[1,1,2,7,9][..], &[1,0,3,7,9], &[3,0,2,7,9,13,22,13,21]] {
            let at=b.words.len() as u32;
            b.words.extend([0,2,7,9]);
            b.words.extend_from_slice(q);
            b.jobs.push([at+4,b.words.len() as u32,at,at+4,BOUND]);
        }
        let at=b.words.len() as u32;
        b.words.extend([0,0,7,9, 1,0,7,10]);
        for q in [[1,0,0,7,8,2,7,9,7,10],[1,0,0,7,8,2,7,9,7,11]] {
            let start=b.words.len() as u32;
            b.words.extend(q);
            b.jobs.push([start,b.words.len() as u32,at,at+8,BOUND]);
        }
    }
    let count = b.jobs.len();""",
    )


def compile_worker(work):
    provider = partial(d.providers, extension=extend)
    h.build(
        work,
        s.inject,
        grid_flags=(
            "-DLIVE_PROOFS",
            "-DLIVE_GOALS",
            "-DLIVE_HIR",
            "-DLIVE_SELECTION",
            "-DLIVE_BOUNDS",
        ),
        driver_flags=("--cfg", "live_proofs", "--cfg", "live_hir"),
        hir=lambda *a: h.hir_provider(*a, selection=provider),
    )


def validate(file, fields, mode, state, name):
    values = json.loads(file.with_suffix(".rules").read_text())
    ex.check(all(type(n) is int and n >= 0 for n in values), file)
    a = fields["bounds"] = dict(zip(KEYS, values, strict=True))
    n = a["admitted"] = sum(values[:3])
    ns = a["ns"] = sum(values[6:9])
    audit = mode == "audit"
    ex.check(
        max(a["lifetime"], a["declaration"]) <= n <= a["attempts"]
        and bool(n) == bool(a["facts"])
        and a["checked"] == (n if audit else 0)
        and a["implied"] <= (a["direct"] if audit else 0)
        and a["declaration_ns"] <= ns
        and bool(a["declaration_ns"]) == bool(a["declaration"] and audit)
        and all(bool(values[k + 6]) == bool(audit and values[k]) for k in range(3)),
        a,
    )
    base.validate(file, fields, mode, state, name)
    q = fields["selection"]
    decl = fields["declarations"]
    ex.check(
        a["declaration"] + decl["admitted"] + fields["sizes"]["declarations"]
        <= decl["evaluations"]
        and a["declaration_ns"] + decl["covered_ns"] + fields["sizes"]["declaration_ns"]
        <= decl["total_ns"]
        and a["projected_wf"] + q["proved_wf"] <= q["wf"]
        and n - a["projected_wf"] + fields["sizes"]["attempts"]
        <= q["evaluations"] - q["wf"],
        a,
    )


def coverage(sample):
    return base.coverage(sample), sorted(
        (
            r["name"],
            *[
                r["bounds"][k]
                for k in KEYS
                if k not in ("checked", "implied") and not k.endswith("_ns")
            ],
        )
        for r in sample["rows"]
    )


def totals(sample):
    rows = sample["rows"]
    d = {k: sum(r["bounds"][k] for r in rows) for k in KEYS + ["admitted", "ns"]}
    for name in ("serde_core", "itertools"):
        (r,) = [r for r in rows if r["name"] == name]
        d[name] = r["bounds"]["admitted"]
    d["threshold_met"] = (
        d["admitted"] >= 10000
        and min(
            d["serde_core"],
            d["itertools"],
            d["projected_wf"] + d["projected_trait"],
            d["direct"],
        )
        > 0
    )
    return d


def report(sample):
    base.report(sample)
    print("extra", totals(sample), flush=True)
    for r in sample["rows"]:
        if r["name"] in ("itertools", "serde_core"):
            print(r["name"], r["bounds"], flush=True)


def verify(root):
    base.verify(root, validator=validate, inventory=coverage)
    sample = json.loads((root / "-1-audit/sample.json").read_text())
    q = {k: sum(r["selection"][k] for r in sample["rows"]) for k in s.FIELDS}
    decision = totals(sample)
    print("bounds", decision, flush=True)
    ex.check(decision["threshold_met"], decision)
    ex.check(
        q["batches"] == 28
        and q["evaluations"] == 371012
        and q["proved_wf"] == 97996
        and q["admitted"] == 99376 + decision["admitted"]
        and base.size_coverage(sample)["meta_sized"] == 242,
        q,
    )
    return decision


if __name__ == "__main__" and len(sys.argv) == 2:
    verify(Path(sys.argv[1]))
elif __name__ == "__main__":
    h.main(
        compiler=compile_worker,
        check=validate,
        prefix="hir-bounds-",
        extra_coverage=coverage,
        report=report,
        verify_products=verify,
    )
