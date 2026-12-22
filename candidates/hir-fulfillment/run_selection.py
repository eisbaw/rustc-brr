"""Run rustc's next solver with batched structural well-formedness obligations."""

from pathlib import Path
import sys
import subprocess
import shutil
import tomllib
import json

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "hir-reborrow"))
import run_hir as h  # noqa: E402
from run_hir import ex, replace  # noqa: E402


def redirect(src):
    for f in src.rglob("*.rs"):
        text = f.read_text()
        if "rustc_trait_selection::" in text:
            f.write_text(text.replace("rustc_trait_selection::", "live_selection::"))
    # The HirTyLowerer trait in pristine rustc_hir_analysis requires
    # ObligationCtxt and FulfillmentError from the original provider.
    path = src / "fn_ctxt/mod.rs"
    replace(
        path,
        "self, FulfillmentError, ObligationCause, ObligationCauseCode, ObligationCtxt,",
        "self, ObligationCause, ObligationCauseCode,",
    )
    with path.open("a") as f:
        f.write(
            "\nuse rustc_trait_selection::traits::{FulfillmentError,ObligationCtxt};\n"
        )
    with (src / "lib.rs").open("a") as f:
        f.write("\npub use live_selection::device;\n")
    path = src / "fn_ctxt/_impl.rs"
    expr = "self.fulfillment_cx.borrow_mut().try_evaluate_obligations(self)"
    replace(
        path,
        f"let result = {expr};",
        f"let result = live_selection::device::select(|| {expr});",
    )
    replace(
        src / "adjust.rs",
        "pub fn begin(mode: &str) {",
        "pub fn begin(mode: &str) {\n    live_selection::device::start(mode);",
    )
    replace(
        src / "adjust.rs", "    v[7]\n}", "    v[7]+live_selection::device::finish()\n}"
    )


def selection(work, args, env, hir, extend=None):
    path = "compiler/rustc_trait_selection"
    ex.check(
        not ex.control.output(
            "git", "status", "--porcelain", "--", path, cwd=ex.control.SOURCE
        ),
        "selection provider drift",
    )
    src = shutil.copytree(ex.control.SOURCE / path, work / "selection") / "src"
    (src / "device.rs").write_text(
        (HERE.parent / "crate-proofs/proof.rs").read_text()
        + "\n"
        + (HERE / "device.rs").read_text()
    )
    if extend:
        extend(src / "device.rs")
    with (src / "lib.rs").open("a") as f:
        f.write("\npub mod device;\n")
    path = src / "solve/fulfill.rs"
    replace(
        path,
        "        let mut errors = TraitErrors::NoErrors;",
        """        let mut selection=crate::device::Selection::enter(infcx);
        let mut errors = TraitErrors::NoErrors;""",
    )
    replace(
        path,
        """                let result = delegate.evaluate_root_goal(
                    obligation.as_goal(),
                    obligation.cause.span,
                    opt_stalled_on.take(),
                );""",
        """                let retry=opt_stalled_on.is_some();
                let mut original=||delegate.evaluate_root_goal(
                    obligation.as_goal(),obligation.cause.span,opt_stalled_on.take());
                let result=match &mut selection {
                    Some(batch)=>batch.evaluate(infcx,obligation,||retry &&
                        compute_goal_fast_path(delegate,obligation.as_goal(),obligation.cause.span).is_some(),original),
                    None=>original(),
                };""",
    )
    replace(
        path,
        "        errors\n    }",
        "        if let Some(batch)=selection{batch.enqueue();}\n        errors\n    }",
    )
    deps = tomllib.loads((src.parent / "Cargo.toml").read_text())["dependencies"]
    lib = work / "liblive_selection.rlib"
    subprocess.run(
        [
            *args,
            "--cfg",
            "live_selection",
            "--crate-type=rlib",
            "--crate-name=live_selection",
            "-Zcrate-attr=feature(rustc_private)",
            *(v for name in deps for v in ("--extern", name.replace("-", "_"))),
            src / "lib.rs",
            "-o",
            lib,
        ],
        env=env,
        check=True,
    )
    redirect(hir)
    return ["--extern", "live_selection=" + str(lib), "-L", str(work)]


def inject(src):
    h.inject(src)
    signature = "pub fn prove_crate(failed: bool) {"
    replace(
        src / "proof.rs",
        signature,
        signature + "\n    live_hir::device::prove_crate(failed);",
    )


def compile_worker(work, provider=selection):
    h.build(
        work,
        inject,
        grid_flags=("-DLIVE_PROOFS", "-DLIVE_GOALS", "-DLIVE_HIR", "-DLIVE_SELECTION"),
        driver_flags=("--cfg", "live_proofs", "--cfg", "live_hir"),
        hir=lambda *a: h.hir_provider(*a, selection=provider),
    )


FIELDS = "attempts admitted proved_wf composite marker checked covered_ns batches blocks contributors negatives wait_ns evaluations wf resolved total_ns wf_ns words".split()


def validate(file, fields, mode, state, name, *, sizes=None):
    h.validate(file, fields, mode, state, name)
    a, b = json.loads(file.with_suffix(".selection").read_text())
    ex.check(len(a) == 12 and all(type(v) is int and v >= 0 for v in a + b), file)
    r = dict(zip(FIELDS, a + b, strict=True))
    fields["selection"] = r
    n = r["admitted"]
    extra = fields.get("bounds", {})
    n_extra = extra.get("admitted", 0)
    extra_ns = extra.get("ns", 0)
    wf_ns = extra.get("wf_ns", 0)
    controls = 3 + 5 * int(bool(n_extra))
    markers = sizes["admitted"] if sizes else 0
    attempted = sizes["attempts"] if sizes else 0
    marker_ns = sizes["ns"] if sizes else 0
    ex.check(
        r["marker"] <= markers
        and r["composite"]
        <= r["proved_wf"]
        == n - markers - n_extra
        <= r["attempts"] - attempted - n_extra
        <= r["wf"]
        <= r["evaluations"]
        and markers <= attempted <= r["evaluations"] - r["wf"],
        r,
    )
    ex.check(bool(r["words"]) == bool(n), r)
    ex.check(r["resolved"] <= n <= r["words"] and r["contributors"] <= n, r)
    ex.check(
        r["batches"]
        == int(bool(n))
        == int(bool(r["wait_ns"]))
        == int(bool(r["contributors"]))
        and r["negatives"] == controls * r["batches"],
        r,
    )
    ex.check(
        r["blocks"]
        == (min(8, (n + controls + 127) // 128) if n and mode != "cpu" else 0),
        r,
    )
    ex.check(r["checked"] == (n if mode == "audit" else 0), r)
    ex.check(
        0
        <= r["covered_ns"] - marker_ns - extra_ns
        <= r["wf_ns"] - wf_ns
        <= r["total_ns"] - marker_ns - extra_ns,
        r,
    )
    for count, k in [
        ("evaluations", "total_ns"),
        ("wf", "wf_ns"),
        ("admitted", "covered_ns"),
    ]:
        ex.check(bool(r[k]) == (mode == "audit" and bool(r[count])), r)
    if name == "serde_derive":
        ex.check(n > 0 and r["composite"] > 0 and r["resolved"] > 0, r)
    state["groups"] += r["blocks"]


def coverage(sample):
    return sorted(
        (
            row["name"],
            *[
                row["selection"][k]
                for k in FIELDS
                if k not in ("checked", "blocks") and not k.endswith("_ns")
            ],
        )
        for row in sample["rows"]
    )


def report(sample):
    (derive,) = (
        row["selection"] for row in sample["rows"] if row["name"] == "serde_derive"
    )
    # Account for the exact selection population before claiming that
    # more than half of original WF processing moved off CPU.
    print(
        "serde_derive audited WF share",
        derive["covered_ns"] / derive["wf_ns"],
        flush=True,
    )
    for row in sample["rows"]:
        if row["name"] in ("serde_derive", "serde_core", "syn", "itertools"):
            print(row["name"], row["selection"], flush=True)


if __name__ == "__main__":
    h.main(
        compiler=compile_worker,
        check=validate,
        prefix="hir-fulfillment-",
        extra_coverage=coverage,
        report=report,
    )
