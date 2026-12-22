"""Profile every frozen CPU release build independently of timed comparisons."""

import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source-confirmation"))
import suite
import segmentation
from confirm import control, baseline, save


def main():
    pool = {5, 6, 7, 8, 15, 16, 17, 18}
    os.sched_setaffinity(0, pool)
    if os.sched_getaffinity(0) != pool:
        raise RuntimeError("CPU affinity mismatch")
    root = Path(tempfile.mkdtemp(prefix="stock-critical-", dir=control.ROOT / "runs"))
    identity = control.preflight()
    baseline.check_cargo_config(root)
    save(
        root / "identity.json",
        dict(**identity, affinity=sorted(pool), snapshot=baseline.snapshot()),
    )
    segmentation.profile(root, suite.SELECT)
    cpu = json.loads((root / "results.json").read_text())["packages"]["compiler"]
    for u in cpu["units"]:
        dest = root / "raw" / u["crate"]
        dest.mkdir(parents=True)
        for f in Path(u["source"]).parent.glob("*.rs"):
            shutil.copyfile(f, dest / f.name)
    if identity != control.preflight():
        raise RuntimeError("input drift")
    save(root / "finished.json", baseline.snapshot())
    print(root)


if __name__ == "__main__":
    main()
