"""Recompile the pinned rustc item checker and batch its goals with body proofs."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "hir-outlives"))
import run_outlives as ref  # noqa: E402
from run_outlives import ex, h, s, replace  # noqa: E402
from products import compare  # noqa: E402


def extend(path):
    ref.extend(path)
    replace(
        path,
        "static ARMED: Cell<bool> = const { Cell::new(false) }",
        "static ARMED: Cell<u8> = const { Cell::new(0) }",
    )
    replace(
        path,
        "    struct Restore(bool);",
        """    with_phase(1,f)
}
pub fn declarations<T>(f: impl FnOnce() -> T) -> T {
    with_phase(2,f)
}
fn with_phase<T>(phase:u8,f: impl FnOnce() -> T) -> T {
    struct Restore(u8);""",
    )
    replace(path, "ARMED.replace(true)", "ARMED.replace(phase)")
    replace(path, "    batch: Batch,", "    declaration: bool,\n    batch: Batch,")
    replace(
        path,
        """        if !ARMED.take()
            || !infcx.in_hir_typeck
            || infcx.considering_regions""",
        """        let declaration=match ARMED.take() {
            1 if infcx.in_hir_typeck && !infcx.considering_regions => false,
            2 if !infcx.in_hir_typeck && infcx.considering_regions => true,
            _ => return None,
        };
        if !infcx.next_trait_solver()""",
    )
    replace(
        path,
        "            batch: Batch::new(),",
        "            declaration,\n            batch: Batch::new(),",
    )
    # Keep lifetime-bearing declaration checks on rustc where their
    # diagnostic origin must survive the subsequent outlives pass.
    replace(
        path,
        "                && !fast_retry()",
        """                && (!self.declaration || no_declaration_effects(resolved))
                && !fast_retry()""",
    )
    replace(
        path,
        "        for (total, n) in TIMES.iter().zip(self.stats) {",
        """        if self.declaration {
            let b=self.batch.counts;
            let [eval,wf,_,total_ns,wf_ns,_]=self.stats;
            for (counter,n) in DECLARATIONS.iter().zip([1,eval,wf,b[1],b[3],b[5],b[6],wf_ns,total_ns]){
                counter.fetch_add(n,Relaxed);
            }
        }
        for (total, n) in TIMES.iter().zip(self.stats) {""",
    )
    replace(
        path, "    write_effects();", "    write_declarations();\n    write_effects();"
    )
    with path.open("a") as f:
        f.write("\n" + (HERE / "declarations.rs").read_text())


def providers(work, args, env, hir, *, extension=extend):
    extra = s.selection(work, args, env, hir, extension)
    path = "compiler/rustc_hir_analysis"
    root = ex.control.SOURCE
    ex.check(
        not ex.control.output("git", "status", "--porcelain", "--", path, cwd=root),
        "declaration provider drift",
    )
    src = shutil.copytree(root / path, work / "analysis") / "src"
    for file in src.rglob("*.rs"):
        text = file.read_text()
        if "rustc_trait_selection::" in text:
            file.write_text(text.replace("rustc_trait_selection::", "live_selection::"))
    replace(
        src / "check/wfcheck.rs",
        "let errors = wfcx.evaluate_obligations_error_on_ambiguity();",
        "let errors = live_selection::device::declarations(|| wfcx.evaluate_obligations_error_on_ambiguity());",
    )
    # Keep all unrelated providers in the pinned driver.
    with (src / "check/mod.rs").open("a") as f:
        f.write("""
pub fn item_providers(p:&mut Providers) {
    p.check_well_formed=wfcheck::check_well_formed;
    p.check_type_wf=wfcheck::check_type_wf;
}
""")
    replace(
        hir / "lib.rs",
        "pub fn provide(providers: &mut Providers) {",
        "pub fn provide(providers: &mut Providers) {\n    live_analysis::check::item_providers(providers);",
    )
    deps = tomllib.loads((src.parent / "Cargo.toml").read_text())["dependencies"]
    lib = work / "liblive_analysis.rlib"
    subprocess.run(
        [
            *args,
            *extra,
            "--crate-type=rlib",
            "--crate-name=live_analysis",
            "-Zcrate-attr=feature(rustc_private)",
            *(v for k in deps for v in ("--extern", k.replace("-", "_"))),
            src / "lib.rs",
            "-o",
            lib,
        ],
        env=env,
        check=True,
    )
    return ["--extern", "live_analysis=" + str(lib), *extra]


def compile_worker(work):
    s.compile_worker(work, provider=providers)


KEYS = "contexts evaluations wf admitted composite checked covered_ns wf_ns total_ns".split()


def validate(file, fields, mode, state, name, *, sizes=None):
    s.validate(file, fields, mode, state, name, sizes=sizes)
    a = json.loads(file.with_suffix(".effects").read_text())
    ex.check(all(type(n) is int and n >= 0 for n in a), file)
    fields["effects"] = a
    goals, facts, checked = a
    q = fields["selection"]
    ex.check(
        bool(facts) == bool(goals)
        and goals <= facts
        and checked == (facts if mode == "audit" else 0),
        a,
    )
    values = json.loads(file.with_suffix(".declarations").read_text())
    ex.check(all(type(n) is int and n >= 0 for n in values), file)
    d = dict(zip(KEYS, values, strict=True))
    fields["declarations"] = d
    ex.check(
        d["composite"] <= d["admitted"] <= d["wf"] <= d["evaluations"]
        and d["contexts"] <= d["evaluations"]
        and bool(d["contexts"]) == bool(d["evaluations"])
        and goals <= q["composite"] - d["composite"]
        and d["checked"] == (d["admitted"] if mode == "audit" else 0),
        d,
    )
    ex.check(
        d["covered_ns"] <= d["wf_ns"] <= d["total_ns"]
        and all(d[k] <= q[k] for k in KEYS[1:]),
        d,
    )
    for count, t in [
        ("admitted", "covered_ns"),
        ("wf", "wf_ns"),
        ("evaluations", "total_ns"),
    ]:
        ex.check(bool(d[t]) == (mode == "audit" and bool(d[count])), d)
    if name == "serde_derive":
        ex.check(
            q["wf"] - d["wf"] == 35348
            and q["evaluations"] - d["evaluations"] == 47946
            and q["proved_wf"] - d["admitted"] == 28961,
            (q, d),
        )
        ex.check((goals, facts) == (1168, 1240), a)


def coverage(sample):
    return ref.coverage(sample), sorted(
        (r["name"], *[r["declarations"][k] for k in KEYS[:5]]) for r in sample["rows"]
    )


def report(sample):
    totals = {k: sum(r["declarations"][k] for r in sample["rows"]) for k in KEYS}
    print("declarations", totals, flush=True)
    for r in sample["rows"]:
        if r["name"] in ("serde_core", "itertools", "serde_derive", "syn"):
            print(r["name"], r["declarations"], flush=True)
    ex.check(totals["admitted"] > 1000 and totals["composite"] > 0, totals)
    # All outlives effects still originate from the earlier body path.
    effects = tuple(map(sum, zip(*(r["effects"] for r in sample["rows"]), strict=True)))
    ex.check(effects == (9628, 10159, 10159), effects)


if __name__ == "__main__":
    h.main(
        compiler=compile_worker,
        check=validate,
        prefix="hir-declarations-",
        extra_coverage=coverage,
        report=report,
        verify_products=compare,
    )
