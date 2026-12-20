import hashlib
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'candidates/mir-graphs'))
import replay_cfg


class GraphChecks(unittest.TestCase):
    def test_graph_integrity(self):
        edges = [[1, 1], [], [0]]
        graph = dict(unit="demo", body="branch", package="p", successors=edges,
                     unreachable=[2], cleanup=[1])
        self.assertEqual(replay_cfg.validate(graph), edges)
        for override in [dict(cleanup=[3]), dict(unreachable=[]), dict(successors=[[1], [2], [3]])]:
            with self.assertRaises(ValueError):
                replay_cfg.validate(dict(graph, **override))
        with self.assertRaises(ValueError):
            replay_cfg.verified(b'bytes', hashlib.sha256(b'stale').hexdigest())

    def test_no_missing_or_duplicate_body(self):
        graph = dict(unit="demo", body="branch", package="p", successors=[[]],
                     unreachable=[], cleanup=[])
        for records in [[], [graph, graph], [dict(graph, package='other')]]:
            with self.assertRaises(ValueError):
                replay_cfg.partition("p", {"demo": 1}, records)
        self.assertEqual(replay_cfg.partition("p", {"demo": 1, "empty": 0}, [graph]),
                         {"demo": [[[]]], "empty": []})
