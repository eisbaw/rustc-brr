"""Cross-check the table oracle and mutation independently of the GPU."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import control

spec = importlib.util.spec_from_file_location(
    "whole", control.ROOT / "candidates/whole-backend/check.py")
whole = importlib.util.module_from_spec(spec)
spec.loader.exec_module(whole)


class WholeTest(unittest.TestCase):
    def test_native_mutation(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(whole, "EXPORTS", 32):
            root = Path(temp)
            source = whole.stress(root)
            client = whole.consumer(root, "table")
            values = []
            for changed in (False, True):
                if changed:
                    source.write_text(source.read_text().replace("= [101,", "= [102,"))
                subprocess.run(["rustc", "-O", "--crate-type=rlib", source, "--out-dir", root],
                               check=True)
                with patch.object(whole, "RUSTC", "rustc"):
                    actual = whole.execute(root / "libtable.rlib", client)
                self.assertEqual(actual, b"".join(whole.arithmetic_oracle(changed)))
                values.append(actual)
            self.assertNotEqual(*values)
