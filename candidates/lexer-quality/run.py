"""Repeat the full library experiment with iterator register forwarding."""
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
library = HERE.parent / "lexer-library"
sys.path.insert(0, str(library))
runpy.run_path(str(library / "run.py"))["main"](HERE, "optimizeIterator")
