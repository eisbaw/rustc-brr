"""Reject wrong GPU schedules even when object bytes are identical."""
import sys
import unittest

import control

sys.path.insert(0, str(control.ROOT / "candidates/unit-parallel"))
import measure_units


class UnitScheduleTest(unittest.TestCase):
    def test_schedule(self):
        measure_units.verify_schedule(b"GPU unit=warp\ninstances=1\n", "warp")
        for log in (b"", b"GPU unit=block", b"GPU unit=warp\nGPU unit=block", b"GPU unit=warps"):
            with self.assertRaises(RuntimeError):
                measure_units.verify_schedule(log, "warp")
