"""Check reproducibility and rejection of incorrect native results without CUDA."""

import unittest

import differential as diff


class DifferentialTest(unittest.TestCase):
    def test_seed(self):
        cases = diff.programs(3)
        self.assertEqual(cases, diff.programs(3))
        self.assertNotEqual(cases, diff.programs(4))
        self.assertEqual(len({case.shape for case in cases}), 160)

    def test_mutation(self):
        rows = [(0, 0, 1, 0), (1, 2**64 - 1, 1, 4)]
        self.assertIsNone(diff.mismatch(rows, ["0", "4"]))
        self.assertEqual(diff.mismatch(rows, ["0", "5"]), (1, 2**64 - 1, 1, 4, "5"))
        with self.assertRaises(ValueError):
            diff.mismatch(rows, ["0"])
