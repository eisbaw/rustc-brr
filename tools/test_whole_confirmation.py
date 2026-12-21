import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "candidates/whole-confirmation"))
import confirm
import selected_model


class WholeConfirmation(unittest.TestCase):
    def test_cargo_build_epoch(self):
        html = "<td>Build start:</td><td>2026-12-21T10:21:53.290407842Z</td>"
        launch = 1_797_848_513_282_167_573
        cargo_ns = selected_model.cargo_epoch_ns(html, launch, 372_978_052)
        self.assertEqual(cargo_ns, 1_797_848_513_290_407_842)
        with self.assertRaisesRegex(RuntimeError, "outside launched process"):
            selected_model.cargo_epoch_ns(html, launch, 1_000)
        with self.assertRaises(ValueError):
            selected_model.cargo_epoch_ns(html.replace("Z", "+01:00"), launch, 372_978_052)

    def test_selected_only(self):
        names = ["unicode_xid", "rustc_lexer", "compiler"]
        units, events = [], []
        for pid, name in enumerate(names):
            units.append(dict(i=pid, name=name, target="lib", duration=1, start=pid,
                              unblocked_units=[], unblocked_rmeta_units=[]))
            events += [
                dict(name="process_name", pid=pid, ph="M", args=dict(name=name)),
                dict(name="process_sort_index", pid=pid, ph="M", args=dict(sort_index=pid*10**6)),
                dict(name="LLVM_module_codegen_emit_obj", pid=pid, ph="X", ts=pid*10**6, dur=400_000)]
        result = selected_model.ceiling(units, events, 0, 3_000_000)
        self.assertEqual(result["stages_us"], 800_000)
        with self.assertRaisesRegex(RuntimeError, "misaligned compiler trace"):
            selected_model.ceiling(units, events, 2_000_000, 3_000_000)
        self.assertEqual(result["selected_units_us"], 2_000_000)
        self.assertEqual(confirm.policy("compiler", "cold"), "gpu")
        with self.assertRaises(RuntimeError):
            confirm.policy("tiny", "cold")

    def test_requires_fresh_physical_calls(self):
        rows = [dict(request=name, object=name, flags=0, nonce=i+1, elf=90, magic=magic,
                     sent=2, complete=4)
                for i, (name, magic) in enumerate(zip(confirm.SELECTED, ["36555047", "37555047"]))]
        stderr = "GPU resident nonce=1 bytes=106\nGPU resident nonce=2 bytes=106\n"
        row = dict(libraries={r["request"]: dict(receipt=r.copy()) for r in rows},
                   start_us=1, end_us=5)
        confirm.verify_service(row, rows, stderr)
        with self.assertRaises(RuntimeError):
            confirm.verify_service(row, rows[:1], stderr)
        rows[0]["sent"] = 0
        with self.assertRaises(RuntimeError):
            confirm.verify_service(row, rows, stderr)
