"""The linked-root check must reject repeated names and LLVM-local copies."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "candidates/whole-cargo"))
from graph import unique_root


class LinkedRoot(unittest.TestCase):
    def test_duplicates(self):
        symbol = "_RNvCs315KESXCqnK_11rustc_lexer11first_token"
        args = ("rustc_lexer", "first_token")
        self.assertEqual(unique_root([symbol], [symbol], *args), symbol)
        for extra in (symbol, symbol + ".llvm.123"):
            with self.assertRaisesRegex(RuntimeError, "duplicate entry"):
                unique_root([symbol], [symbol, extra], *args)
            with self.assertRaisesRegex(RuntimeError, "duplicate entry"):
                unique_root([extra, symbol], [symbol], *args)
