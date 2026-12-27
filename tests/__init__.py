"""Make sibling fixtures importable from both scripts and discovery."""
from pathlib import Path
import sys

fixtures = str(Path(__file__).resolve().parent)
if fixtures not in sys.path:
    sys.path.insert(0, fixtures)
