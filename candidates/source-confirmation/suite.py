"""One isolated executable experiment per invocation. Compare results only on matched builds."""

import json
import os
from pathlib import Path
import random
import sys
import traceback

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / x) for x in ("coverage-model", "source-flat-cpu")]
import profiles  # noqa: F401 - initializes shared profiling imports
import compare_flat as flat
from confirm import save, identity, require, check, baseline, corpus, confirmation, stats, SEED
from measure_source import restore

# Cargo targets are package specific. The names here use rustc's crate spelling.
SELECT = {
    "tiny": ("bench_input", "tiny"),
    "args-cli": ("bench_input", "pico_args", "args_cli"),
    "generic": ("itertools", "generic"),
    "compiler": ("unicode_xid", "rustc_lexer"),
    "derive-json": (),
}
MASK = 31


def developer(root):
    """Debug information and overflow checks exclude the native policy in dev."""
    rng = random.Random(SEED)
    summary = {}
    with (root / "developer.jsonl").open("x", buffering=1) as log:
        for name, args in corpus.cases().items():
            for scenario in baseline.SCENARIOS[1:]:
                key = name + "-" + scenario
                groups = []
                for i, order in enumerate(confirmation.orders(rng, ["stock", "disabled"])):
                    group = {}
                    for mode in order:
                        folder = root / f"{key}-{i}-{mode}"
                        folder.mkdir()
                        row = dict(
                            name=name,
                            scenario=scenario,
                            mode=mode,
                            iteration=i,
                            folder=folder.name,
                            load=os.getloadavg(),
                        )
                        try:
                            role = "stock" if mode == "stock" else "fork"
                            row.update(
                                confirmation.developer(folder, name, *args, role, scenario, i)
                            )
                            for path in folder.glob("*.stderr"):
                                text = path.read_text()
                                require("GPU " not in text and "jobserver" not in text, path)
                        except (Exception, SystemExit):
                            row["failure"] = traceback.format_exc()
                            raise
                        finally:
                            print(json.dumps(row), file=log)
                        group[mode] = row
                    groups.append(group)
                summary[key] = stats.fold(groups, "disabled", rng)
                print(key, summary[key]["speedup"]["median"], flush=True)
    save(root / "results.json", summary)


def run(phase):
    os.sched_setaffinity(0, flat.CPUS)
    require(os.sched_getaffinity(0) == flat.CPUS, "affinity")
    require(
        not any(k.startswith(("GPU_", "RUSTC_GPU_")) for k in os.environ), "ambient GPU overrides"
    )
    require(set(SELECT) == set(corpus.cases()), "unexpected frozen workload")
    root = check.begin("source-confirmation-" + phase + "-")
    try:
        initial = json.loads((root / "identity.json").read_text())
        workers = flat.identity()
        save(
            root / "policy.json",
            dict(
                seed=SEED,
                phase=phase,
                selection=SELECT,
                jobs=corpus.JOBS,
                mask=MASK,
                affinity=sorted(flat.CPUS),
                slots=2,
                workers=workers,
                rustflags="",
                snapshot=baseline.snapshot(),
                cases=corpus.cases(),
                repetitions=baseline.REPETITIONS,
                cargo_home=str(baseline.check_cargo_config(root)),
                restore=restore(root),
            ),
        )
        if phase == "profiles":
            from segmentation import profile

            profile(root, SELECT)
        elif phase == "developer":
            developer(root)
        elif phase == "release":
            from release import release

            release(root, SELECT, MASK)
        else:
            raise ValueError(phase)
        require(identity() == initial and flat.identity() == workers, "changed experiment inputs")
        baseline.check_cargo_config(root)
        save(root / "finished.json", baseline.snapshot())
        print(root / "results.json", flush=True)
    except (Exception, SystemExit):
        (root / "failure.log").write_text(traceback.format_exc())
        raise


if __name__ == "__main__":
    run(sys.argv[1])
