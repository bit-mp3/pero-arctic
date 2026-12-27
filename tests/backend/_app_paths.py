"""Use the application's source tree for both discovery and standalone tests."""
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parents[2] / "source"
if str(SOURCE) not in sys.path:
    sys.path.insert(0, str(SOURCE))
