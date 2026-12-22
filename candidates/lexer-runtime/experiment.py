"""Use the four-crate graph's complete build and edit protocol before timing programs."""

import importlib.util
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "source_graph", HERE.parent / "graph-source/experiment.py"
)
graph = importlib.util.module_from_spec(spec)
spec.loader.exec_module(graph)
graph.OUT = graph.ROOT / "runs" / HERE.name
root = graph.main()
# Isolate the older graph-codegen harness's imports and affinity.
subprocess.run([sys.executable, "-Bu", HERE / "profile.py", root], check=True)
