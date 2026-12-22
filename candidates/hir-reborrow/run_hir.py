"""Compile the pinned rustc HIR and MIR providers against one persistent grid."""

from pathlib import Path
import itertools
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import tomllib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "mir-goals"))
import run_goals as mir  # noqa: E402
from run_goals import build, ex, replace  # noqa: E402


def hir_provider(work, args, env, selection=None):
    control = ex.control
    path = "compiler/rustc_hir_typeck"
    ex.check(
        not control.output(
            "git", "status", "--porcelain", "--", path, cwd=control.SOURCE
        ),
        "HIR provider drift",
    )
    copy = shutil.copytree(control.SOURCE / path, work / "hir")
    src = copy / "src"
    shutil.copyfile(HERE / "adjust.rs", src / "adjust.rs")
    replace(src / "lib.rs", "mod autoderef;", "pub mod adjust;\nmod autoderef;")
    replace(
        src / "lib.rs",
        "    fcx.check_repeat_exprs();",
        "    fcx.resolve_arguments();\n    fcx.check_repeat_exprs();",
    )
    replace(
        src / "typeck_root_ctxt.rs",
        "pub(crate) struct TypeckRootCtxt<'tcx> {",
        """pub(crate) struct TypeckRootCtxt<'tcx> {
    pub(crate) reborrows:RefCell<crate::adjust::Batch<'tcx>>,""",
    )
    replace(
        src / "typeck_root_ctxt.rs",
        "        TypeckRootCtxt {",
        "        TypeckRootCtxt {\n            reborrows:Default::default(),",
    )
    replace(
        src / "fn_ctxt/checks.rs",
        """            let coerce_error =
                self.coerce(provided_arg, checked_ty, coerced_ty, AllowTwoPhase::Yes, None).err();""",
        """            let coerce_error = if matches!(call_expr.kind,ExprKind::Call(..)|ExprKind::MethodCall(..))
                && self.defer_argument(provided_arg,checked_ty,coerced_ty) {
                None
            } else {
                self.coerce(provided_arg,checked_ty,coerced_ty,AllowTwoPhase::Yes,None).err()
            };""",
    )
    with (src / "coercion.rs").open("a") as out:
        out.write("""
impl<'a,'tcx> FnCtxt<'a,'tcx>{
 pub(crate) fn reference_adjustments(&self,expr:&'tcx hir::Expr<'tcx>,source:Ty<'tcx>,target:Ty<'tcx>)->Vec<Adjustment<'tcx>>{
    let c=Coerce::new(self,self.cause(expr.span,ObligationCauseCode::ExprAssignable),AllowTwoPhase::Yes,
        self.tcx.expr_guaranteed_to_constitute_read_for_never(expr));
    let ok=self.commit_if_ok(|_|c.coerce(source,target)).expect("original reference coercion");
    assert!(ok.obligations.is_empty() && ok.value.1==target);
    ok.value.0
 }
}
""")
    extra = selection(work, args, env, src) if selection else []
    deps = tomllib.loads((copy / "Cargo.toml").read_text())["dependencies"]
    lib = work / "liblive_hir.rlib"
    subprocess.run(
        [
            *args,
            *extra,
            "--crate-type=rlib",
            "--crate-name=live_hir",
            "-Zcrate-attr=feature(rustc_private)",
            *(v for name in deps for v in ("--extern", name.replace("-", "_"))),
            src / "lib.rs",
            "-o",
            lib,
        ],
        env=env,
        check=True,
    )
    return ["--extern", "live_hir=" + str(lib), *extra]


def inject(src):
    mir.inject(src)
    path = src / "proof.rs"
    replace(path, '        "gpu" => 2,', '        "hir" => 4,\n        "gpu" => 2,')
    replace(
        path,
        "worker: MODE.load(Relaxed) != 1",
        "worker: matches!(MODE.load(Relaxed),2|3)",
    )
    replace(path, "assert_eq!(c[8]+", "assert_eq!(live_hir::adjust::finish()+c[8]+")


def compile_worker(work):
    build(
        work,
        inject,
        grid_flags=("-DLIVE_PROOFS", "-DLIVE_GOALS", "-DLIVE_HIR"),
        driver_flags=("--cfg", "live_proofs", "--cfg", "live_hir"),
        hir=hir_provider,
    )


FIELDS = "arguments deferred identities shared single two_phase batches blocks wait_ns audited original_ns host".split()


def validate(file, fields, mode, state, name):
    mir.validate(file, fields, "cpu" if mode == "hir" else mode, state, name)
    vals = json.loads(file.with_suffix(".adjust").read_text())
    ex.check(all(type(x) is int and x >= 0 for x in vals), file)
    a = dict(zip(FIELDS, vals, strict=True))
    fields["adjust"] = a
    n = a["deferred"]
    ex.check(sum(vals[2:6]) == n <= a["arguments"] and not a["single"], a)
    ex.check(
        a["batches"] <= n and bool(a["batches"]) == bool(n) == bool(a["wait_ns"]), a
    )
    ex.check(
        a["audited"] == (n if mode == "audit" else 0)
        and bool(a["original_ns"]) == bool(a["audited"]),
        a,
    )
    ex.check(a["host"] == (n if mode == "cpu" else 0), a)
    ex.check(
        a["blocks"] == 0
        if mode == "cpu"
        else a["batches"] <= a["blocks"] <= 8 * a["batches"],
        a,
    )
    state["groups"] += a["blocks"]
    if name == "serde_derive":
        ex.check(
            a["two_phase"] > 0 and a["batches"] > 0, "missing serde_derive reborrows"
        )


def overlap(worker, root, mode, check=validate):
    folder = root / ("overlap-" + mode)
    folder.mkdir()
    with ex.grid(worker, folder, mode) as state:
        compiler = ex.control.RUSTC if mode == "stock" else worker / "rustc"
        p = subprocess.run(
            [
                compiler,
                "--sysroot",
                ex.control.SYSROOT,
                "--edition=2021",
                "--crate-type=lib",
                "--out-dir",
                folder,
                HERE / "overlap.rs",
            ],
            env=ex.options(worker, folder, mode),
            capture_output=True,
            timeout=30,
        )
        (folder / "diagnostic.txt").write_bytes(p.stderr)
        ex.check(
            p.returncode == 1
            and b"error[E0499]" in p.stderr
            and not list(folder.glob("*.rlib")),
            folder,
        )
        rows = ex.logs(folder, mode, state, proofs=check)
        if mode != "stock":
            ex.check(len(rows) == 1 and rows[0]["adjust"]["two_phase"] == 2, rows)
    return ex.digest(folder / "diagnostic.txt")


def trial(worker, root, mode, group, check=validate):
    sample = ex.trial(worker, root, mode, group, proofs=check)
    folder = root / f"{group}-{mode}"
    deps = folder / "target/release/deps"
    for glob in ("libserde_derive-*.so", "libserde-*.rlib", "libserde-*.rmeta"):
        (artifact,) = deps.glob(glob)
        sample["hashes"][artifact.name] = ex.digest(artifact)
    ex.save(folder / "sample.json", sample)
    return sample


def coverage(s):
    return sorted(
        (
            r["name"],
            r["solves"],
            r["regions"],
            r["clauses"],
            *[r["adjust"][k] for k in FIELDS[:7]],
        )
        for r in s["rows"]
    )


def proofs(s):
    return sorted((r["name"], r["admitted"], r["goal_counts"]) for r in s["rows"])


def orders():
    base = list(itertools.permutations(["stock", "cpu", "hir"]))
    return [(*o[: i % 4], "gpu", *o[i % 4 :]) for i, o in enumerate(base)]


def summary(trials):
    ex.check(
        [(s["group"], s["mode"]) for s in trials]
        == [(i, m) for i, o in enumerate(orders()) for m in o],
        "order",
    )
    times = {m: [s["wall_ns"] for s in trials if s["mode"] == m] for m in orders()[0]}
    stats = {m: statistics.median(v) / 1e6 for m, v in times.items()}
    for m in ("hir", "gpu"):
        stats[m + "_startup_ms"] = (
            statistics.median(
                s["wall_ns"] + s["startup_ns"] for s in trials if s["mode"] == m
            )
            / 1e6
        )
        for c in ("stock", "cpu"):
            stats[m + "_wins_vs_" + c] = sum(
                g < t for g, t in zip(times[m], times[c], strict=True)
            )
    return stats


def main(
    compiler=compile_worker,
    check=validate,
    prefix="hir-reborrow-",
    extra_coverage=lambda s: (),
    report=None,
    verify_products=None,
):
    os.sched_setaffinity(0, ex.POOL)
    ex.check(
        os.sched_getaffinity(0) == ex.POOL
        and not any(k.startswith("LIVE_") for k in os.environ),
        "environment",
    )
    root = Path(tempfile.mkdtemp(dir=ex.BASE / "runs", prefix=prefix))
    print(root, flush=True)
    identity = ex.control.preflight()
    ex.save(root / "identity.json", identity)
    worker = root / "worker"
    worker.mkdir()
    compiler(worker)
    ex.baseline.check_cargo_config(root)
    hashes = {k: ex.digest(worker / k) for k in ("server", "rustc")}
    shutil.copytree(ex.corpus.SUITE, root / "workspace")
    invalid = {
        m: ex.negative(worker, root, m, proofs=check)
        for m in ("stock", "cpu", "audit", "gpu", "hir")
    }
    ex.check(len(set(invalid.values())) == 1, invalid)
    negative = {m: overlap(worker, root, m, check) for m in invalid}
    ex.check(len(set(negative.values())) == 1, negative)
    reference = trial(worker, root, "stock", -1, check)
    audit = trial(worker, root, "audit", -1, check)
    ex.check(audit["hashes"] == reference["hashes"], "audit parity")
    (derive,) = (r for r in audit["rows"] if r["name"] == "serde_derive")
    reached = derive["adjust"]["two_phase"] >= 5000
    print("serde_derive 5000 reborrows", reached, flush=True)
    for row in audit["rows"]:
        if row["name"] in ("serde_derive", "serde", "derive_json", "syn"):
            print(row["name"], row["adjust"], flush=True)
    if report:
        report(audit)
    trials = []
    for group, order in enumerate(orders()):
        for mode in order:
            sample = trial(worker, root, mode, group, check)
            ex.check(sample["hashes"] == reference["hashes"], "artifact parity")
            if mode != "stock":
                ex.check(coverage(sample) == coverage(audit), "adjustment count drift")
                ex.check(
                    extra_coverage(sample) == extra_coverage(audit), "selection drift"
                )
                if mode == "gpu":
                    ex.check(proofs(sample) == proofs(audit), "MIR coverage drift")
                else:
                    ex.check(
                        all(
                            r["admitted"] == 0 and r["goals"]["attempts"] == 0
                            for r in sample["rows"]
                        ),
                        "unexpected MIR work",
                    )
            trials.append(sample)
    ex.check(all(ex.digest(worker / k) == v for k, v in hashes.items()), "worker drift")
    stats = summary(trials)
    if verify_products:
        verify_products(root)
    ex.save(
        root / "results.json",
        dict(
            invalid=invalid,
            overlap=negative,
            coverage_threshold_met=reached,
            trials=trials,
            summary=stats,
            workers=hashes,
            cpu_pool=sorted(ex.POOL),
            command=ex.COMMAND,
        ),
    )
    print(root, stats)


if __name__ == "__main__":
    main()
