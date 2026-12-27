"""Allow the standalone test scripts to share fixtures when run as a package."""
from pathlib import Path
import sys

fixtures = str(Path(__file__).resolve().parent)
if fixtures not in sys.path:
    sys.path.insert(0, fixtures)
