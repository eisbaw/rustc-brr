import random
import unittest

import confirmation as c


class Confirmation(unittest.TestCase):
    def test_inactive_dispatch_rejected(self):
        for rows in ([], [[1, 0, 1, 2, 3, 4, 5, 6, 7, 0, 42]]):
            with self.assertRaises(ValueError):
                c.check_calls(rows, 1)
        with self.assertRaises(ValueError):
            c.check_calls([[1, 0, 1, 2, 3, 4, 5, 6, 7, 1, 42]], 0)

    def test_roles(self):
        wrong = c.settings("compiler", "stock")
        with self.assertRaises(ValueError):
            c.check_role("compiler", "cold", wrong)
        self.assertNotIn("RUSTC_GPU_RLIB", c.settings("generic", "cold"))

    def test_balanced_pairs(self):
        rounds = list(c.orders(random.Random(1), ["a", "b", "c"]))[1:]
        self.assertEqual(len(rounds), 10)
        for a,b in (("a","b"), ("a","c"), ("b","c")):
            self.assertEqual(sum(r.index(a) < r.index(b) for r in rounds), 5)

    def test_equal_package_weight_and_balance(self):
        import confirmation_report as report
        constant = {"a":{"speedup":{"pairs":[1]*10}}, "b":{"speedup":{"pairs":[4]*10}}}
        self.assertEqual(report.suite(constant, random.Random(1))["ci95"], [2,2])
        with self.assertRaisesRegex(ValueError, "Unbalanced"):
            report.fold([dict(stock=1, cold=1)]*11, "cold", random.Random(1))

    def test_swapped_compilers_and_phases(self):
        import confirmation_report as report
        identity = dict(rustc="/control", candidate=dict(rustc="/fork"))
        row = dict(name="tiny", mode="cold", settings={"RUSTC":"/fork"})
        with self.assertRaisesRegex(ValueError, "recorded compiler"):
            report.verify_settings(identity, row)
        row["settings"]["RUSTC_GPU_FRONTEND"] = "8"
        report.verify_settings(identity, row)
        row["settings"]["RUSTC"] = "/control"
        with self.assertRaisesRegex(ValueError, "recorded compiler"):
            report.verify_settings(identity, row)
        from collections import defaultdict
        for key in ("sysroot_sha256", "cargo", "host", "linker"):
            with self.assertRaisesRegex(ValueError, key):
                report.verify_environment([defaultdict(str), defaultdict(str, {key:"changed"})])
