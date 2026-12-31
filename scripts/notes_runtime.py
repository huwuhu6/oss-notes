"""Check the interpreter before any notes CLI changes files."""
from pathlib import Path
import sys


def require_python():
    version = (Path(__file__).resolve().parents[1] / ".python-version").read_text("ascii").strip()
    current = f"{sys.version_info.major}.{sys.version_info.minor}"
    if current != version:
        sys.exit(f"OSS Notes requires Python {version}, found {current}. "
                 "On Windows use .\\scripts\\python.ps1 or specify the interpreter path.")
