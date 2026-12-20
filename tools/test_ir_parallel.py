"""Reject wrong schedules and changed facts even with identical native bytes."""
import sys
import unittest

import control

sys.path.insert(0, str(control.ROOT / "candidates/ir-parallel"))
from measure_ir import compare, facts


class IRTest(unittest.TestCase):
    def test_compare(self):
        log = b"facts 0 0 0 1 3 1 1 0 0 1 1 13 1 0"
        expected, _ = facts(log, True)
        with self.assertRaises(RuntimeError):
            facts(log, False)
        with self.assertRaises(RuntimeError):
            facts(log + b"\n" + log, True)
        cpu, _ = facts(log.replace(b"1 3 1", b"0 2 1"), False)
        compare(expected, cpu)
        for replacement in (b"0 13 1 0", b"1 0 1 0", b"1 13 0 0", b"1 13 1 1"):
            with self.assertRaises(RuntimeError):
                compare(expected, facts(log.replace(b"1 13 1 0", replacement), True)[0])
