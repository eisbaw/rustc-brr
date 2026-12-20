import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "candidates/unit-streams"))
from activity import overlap_us


class DeviceOverlap(unittest.TestCase):
    def test_non_overlapping(self):
        self.assertEqual(overlap_us([(1, 0, 100), (2, 100, 200)]), 0)

    def test_overlap_counted_once(self):
        self.assertEqual(overlap_us([(1, 0, 10000), (2, 1000, 9000), (3, 2000, 11000)]), 9)

    def test_invalid_request_mapping(self):
        with self.assertRaises(ValueError):
            overlap_us([(1, 1, 10), (1, 3, 20)])
