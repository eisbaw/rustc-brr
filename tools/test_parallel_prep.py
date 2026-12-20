"""Reject missing profiles and unexpected scheduling before interpreting measurements."""
from pathlib import Path
import sys
import tempfile
import unittest

import control

sys.path.insert(0, str(control.ROOT / "candidates/parallel-prep"))
import prep


class PrepTests(unittest.TestCase):
    def test_schedule(self):
        env = dict(prep.RANK, **prep.TRACE, **prep.AUTO)
        traces = [
            "GPU_PREP itertools typeck 1024 4 true 100 1 381 4 0",
            "GPU_PREP tiny mir 1 1 false 10 0 8 1 0",
            "GPU_PREP regex_syntax pack 3 4 false 10 2 7 1 272",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "stderr"
            log.write_text("\n".join(traces))
            self.assertEqual(len(prep.stages(log, env)), 3)
            for bad in ["", "warning: jobserver unavailable", traces[0].replace("true", "false"),
                        traces[1].replace("1 1", "1 4"), traces[2].replace("false", "true")]:
                log.write_text(bad)
                with self.assertRaises(RuntimeError):
                    prep.stages(log, env)


if __name__ == "__main__":
    unittest.main()
