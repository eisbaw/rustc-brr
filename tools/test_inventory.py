"""Wave two measurement and MIR ingestion gates."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import control
import inventory


class Inputs(unittest.TestCase):
    def test_header_and_frozen_source_drift(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(control, "ROOT", Path(tmp)):
            root = Path(tmp)
            (root / "runs").mkdir()
            (root / "runs/worker").write_text("identical binary")
            header = root / "candidates/unit-parallel/sub/warp.cuh"
            header.parent.mkdir(parents=True)
            header.write_text("before")
            (root / "runs/worker.json").write_text(json.dumps(control.worker_identity()))
            control.verified_worker()
            header.write_text("after")
            with self.assertRaisesRegex(SystemExit, "worker"):
                control.verified_worker()
            workload = root / "candidates/real-rust/Cargo.lock"
            workload.parent.mkdir()
            workload.write_text("before")
            pinned = control.candidate_sources()
            workload.write_text("after")
            self.assertNotEqual(pinned, control.candidate_sources())

    def test_wrong_role(self):
        with self.assertRaisesRegex(ValueError, "compiler"):
            inventory.check_role("candidate", str(control.RUSTC))

    def test_unverified_worker(self):
        with patch.dict(os.environ, RUSTC_GPU_BACKEND="/foreign/worker"):
            with self.assertRaisesRegex(SystemExit, "RUSTC_GPU_BACKEND"):
                inventory.inventory(None, "candidate", "", False)

    def test_dump_flags(self):
        with patch.dict(os.environ, RUSTC="compiler"):
            env = inventory.dump_env(Path("/tmp/target"), Path("/tmp/dump"), "-Cpanic=abort")
            self.assertEqual(env["RUSTFLAGS"], "-Cpanic=abort")

    def test_graph(self):
        mir = "    bb0: {\n    bb1 (cleanup): {\n    bb2: {\n"
        dot = """digraph Mir_0_3 {
    bb0__0_3 [shape="none"];
    bb1__0_3 [shape="none"];
    bb2__0_3 [shape="none"];
    bb0__0_3 -> bb1__0_3 [label="unwind"];
}
"""
        data = inventory.parse_graph(mir, dot)
        self.assertEqual(data["successors"], [[1], [], []])
        self.assertEqual(data["cleanup"], [1])
        self.assertEqual(data["unreachable"], [2])
        for bad in (dot[:-3], dot.replace("-> bb1", "-> bb5"), dot.replace(" -> ", " => ")):
            with self.assertRaises(ValueError):
                inventory.parse_graph(mir, bad)
