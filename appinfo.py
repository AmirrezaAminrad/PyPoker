"""App version and the folder that holds user files (config, stats, history, music)."""
from __future__ import annotations

import sys
from pathlib import Path

VERSION = "0.0.7"

# A one-file exe runs from a temp dir deleted on exit, so user files live next to the exe.
APP_DIR = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
           else Path(__file__).resolve().parent)
