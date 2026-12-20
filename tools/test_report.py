import unittest

from report import replay, timeline


class HeadroomTests(unittest.TestCase):
    def test_nested_codegen_and_simultaneous_link(self):
        events = [(1, 0, 40, "codegen_module"), (1, 10, 30, "LLVM_module_optimize"),
                  (2, 20, 50, "link_binary"), (3, 10, 20, "LLVM_module_codegen")]
        result = timeline(events, [(5, 10)], 60)
        self.assertEqual(result["eligible_union_us"], 40)
        self.assertEqual(result["exclusive_us"], 15)
        self.assertEqual(result["partition_us"], {
            "lower": 5, "build_script": 5, "object": 10, "link": 30, "unclassified": 10,
        })

    def test_removing_critical_work_exposes_another_path(self):
        units = [
            dict(i=0, start=0, duration=10, unblocked_units=[2], unblocked_rmeta_units=[]),
            dict(i=1, start=0, duration=7, unblocked_units=[], unblocked_rmeta_units=[]),
            dict(i=2, start=10, duration=3, unblocked_units=[], unblocked_rmeta_units=[]),
        ]
        # Unit 1 becomes critical once unit 0 takes zero time.
        self.assertEqual(replay(units, lambda u, t: t if u["i"] == 0 else 0), 10)

    def test_metadata_released_before_later_codegen(self):
        units = [
            dict(i=0, start=0, duration=10, unblocked_units=[], unblocked_rmeta_units=[1],
                 sections=[["frontend", {"start": 0, "end": 2}]]),
            dict(i=1, start=5, duration=8, unblocked_units=[], unblocked_rmeta_units=[]),
        ]
        self.assertEqual(replay(units, lambda u, t: min(3, max(0, t - 2)) if u["i"] == 0 else 0), 13)
