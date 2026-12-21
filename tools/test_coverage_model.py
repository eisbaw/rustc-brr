import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "candidates/coverage-model"))
import schedule_model as model


def unit(i, name, start):
    return dict(i=i, name=name, target="", start=start, duration=1, unblocked_units=[],
                unblocked_rmeta_units=[], kind="lib", crate=name, package_id=name, pid=i)


class CriticalPath(unittest.TestCase):
    def setUp(self):
        self.units = [unit(i, name, i) for i, name in enumerate(model.SELECTED)]
        self.data = []
        for u in self.units:
            self.data += [
                dict(name="process_name", pid=u["pid"], ph="M", args=dict(name=u["name"])),
                dict(name="LLVM_module_codegen_emit_obj", pid=u["pid"], ph="X",
                     ts=u["start"]*10**6, dur=400_000),
                dict(name="LLVM_module_optimize", pid=u["pid"], ph="X",
                     ts=u["start"]*10**6+300_000, dur=200_000),
            ]

    def test_overlap_once_and_keep_launch(self):
        row = model.reduce(self.units, self.data, 0, 2_500_000, 100_000, model.SELECTED)
        self.assertEqual(row["selected_backend_us"], 1_000_000)
        self.assertEqual(row["selected_units_us"], 2_000_000)
        self.assertEqual(row["partition_us"]["unclassified"], 1_500_000)
        self.assertEqual(sum(row["partition_us"].values()), 2_500_000)
        self.assertEqual(row["partition_us"]["object"], 800_000)
        self.assertEqual(row["units"][0]["marginal_us"], 1_000_000)

    def test_metadata_edge_and_parallel_sibling(self):
        self.units[0].update(unblocked_rmeta_units=[1], rmeta_time=.4)
        self.units[1].update(start=.4)
        for event in self.data:
            if event["ph"] == "X" and event["pid"] == 1:
                event["ts"] -= 600_000
        row = model.reduce(self.units, self.data, 0, 1_500_000, 0, model.SELECTED)
        self.assertEqual(row["units"][0]["marginal_us"], 400_000)
        self.assertEqual(row["units"][1]["marginal_us"], 400_000)
        self.assertEqual(row["selected_units_us"], 1_400_000)

    def test_shifted_epoch_and_missing_selection(self):
        with self.assertRaisesRegex(RuntimeError, "misaligned"):
            model.reduce(self.units, self.data, 500_000, 2_500_000, 0, model.SELECTED)
        with self.assertRaisesRegex(RuntimeError, "selection"):
            model.reduce(self.units[:1], self.data[:3], 0, 2_500_000, 0, model.SELECTED)

    def test_selected_winner_removed_once(self):
        self.units[0]["package_id"] = "registry+winner"
        generic = model.reduce(self.units, self.data, 0, 2_500_000, 0, model.SELECTED)
        other = model.reduce([unit(i, name, i) for i, name in enumerate(model.SELECTED)],
                             self.data, 0, 2_500_000, 0)
        model.estimate({"generic": generic, "derive-json": other})
        self.assertEqual(generic["plus_winner_us"], generic["selected_units_us"])

    def test_physical_clock(self):
        u = self.units[0]
        request = dict(sent=500, accepted=501, received=502, begin=505, complete=515, finish=516)
        model.physical(u, [(400, 600, "gpu_worker")], request, 0)
        with self.assertRaisesRegex(RuntimeError, "outside"):
            model.physical(u, [(400, 600, "gpu_worker")], request, 110)
        with self.assertRaisesRegex(RuntimeError, "ordering"):
            model.physical(u, [(400, 600, "gpu_worker")], dict(request, begin=498), 0)

    def test_tiebreak(self):
        rows = [dict(graph=g, package_id=p, crate=p, marginal_us=123)
                for g,p in [("generic","a"), ("derive-json","z"), ("derive-json","a")]]
        self.assertEqual(model.rank(rows)[0], rows[-1])


class NativeChecks(unittest.TestCase):
    def test_correct_checksum_still_requires_exact_output(self):
        import quality
        command = [sys.executable, "-c", """
from time import monotonic_ns
import sys
a = monotonic_ns()
b = monotonic_ns() + 1
sys.stdout.buffer.write(bytes(8))
print(a,a,b,b,b,0,file=sys.stderr)
"""]
        self.assertEqual(quality.execute(command, bytes(8), 0)["checksum"], 0)
        with self.assertRaisesRegex(RuntimeError, "checksum mismatch"):
            quality.execute(command, b"wrong", 0)
        with self.assertRaisesRegex(RuntimeError, "checksum mismatch"):
            quality.execute(command, bytes(8), 1)

    def test_model_count(self):
        import quality
        with self.assertRaisesRegex(RuntimeError, "model vector"):
            quality.stimulus("models", bytes(8*8191))
