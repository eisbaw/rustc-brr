"""Standalone indexed control. Run from a pristine b9b4747 replay, using its own cache."""

import os
from pathlib import Path
import runpy
import sys

REVISION = "b9b47475225cde8566d550076df84973490a4bc5"
BASE = Path.cwd() / "candidates"
sys.path.insert(0, str(BASE / "graph-replay"))
replay = runpy.run_path(str(BASE / "graph-replay/run.py"))
variants = replay["variants"]


class Indexed(replay["Replay"]):
    def __init__(self, *args, modes=("stock", "cpu-indexed", "gpu-indexed")):
        self.active_modes = modes
        super().__init__(*args)
        # Replay writes its own default plan during construction. These
        # independent screens have their own modes, fixed before timing.
        self.report["modes"] = self.active_modes
        self.report["coverage"]["replaced"] = [
            "Indexed uses five children. Session arms, when selected, combine lexer projection and metadata into one of four children."
        ]
        self.g.write(self.root / "indexed-plan.json", self.report)
        (self.root / "indexed-plan.json").replace(self.root / "plan.json")

    def tools(self):
        return variants.pins(
            self.g, self.d, ("cpu-indexed", "gpu-indexed"), self.report["native_tools"]
        )


if __name__ == "__main__":
    from subprocess import check_output

    if (
        check_output(["git", "rev-parse", "HEAD"], text=True).strip() != REVISION
        or (BASE / "lexer-session").exists()
    ):
        raise SystemExit("use a clean b9b4747 control checkout")
    os.sched_setaffinity(0, {5, 6, 7, 8, 15, 16, 17, 18})
    exp = Indexed(False, False, False)
    r, g = exp.report, exp.g
    r.update(
        selector="indexed",
        modes=["stock", "cpu-indexed", "gpu-indexed"],
        script=Path(__file__).read_text(),
    )
    for width in (1, 8):
        rows = r[str(width)] = {}
        for mode in r["modes"]:
            tag = f"control-{width}-{mode}"
            with exp.worker(mode, tag, width) as srv:
                rows[mode] = (exp.single if width == 1 else exp.concurrent)(
                    mode, tag, srv, True, True
                )
        g.parity([t for m, s in rows.items() if m != "stock" for t in s["targets"]])
    g.require(
        exp.checkout() == r["checkout"] and exp.tools() == r["tools"], "changed control"
    )
    g.write(exp.root / "results.json", r)
    print(exp.root / "results.json")
