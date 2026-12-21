"""GX10 TASK-048. Never run other project jobs concurrently."""

import json
import os
import traceback

from profiles import collect, confirm, baseline, save, require
import quality


def run(root):
    require(not any(k.startswith(("GPU_", "RUSTC_GPU_")) for k in os.environ),
            "clear ambient compiler settings")
    initial = json.loads((root/"identity.json").read_text())
    save(root/"setup.json", dict(seed=confirm.SEED, worker=confirm.resident.identity(),
         snapshot=baseline.snapshot(), affinity=sorted(os.sched_getaffinity(0)),
         cargo_home=str(baseline.check_cargo_config(root))))
    collect(root)
    quality.measure(root/"native")
    quality.developer(root/"developer")
    require(initial == confirm.identity(), "identity changed during sampling")
    save(root/"finished.json", baseline.snapshot())


if __name__ == "__main__":
    root = confirm.check.begin("coverage-model-")
    try:
        run(root)
    except (Exception, SystemExit):
        (root/"failure.log").write_text(traceback.format_exc())
        raise
    print(root, flush=True)
