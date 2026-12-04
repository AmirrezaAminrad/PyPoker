"""Write the exe icon (drawn by gfx/icon.py) for PyInstaller's --icon.

Usage:
    python tools/make_icon.py [--out build/icon.ico]
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from gfx.icon import ico_bytes  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=str(ROOT / "build" / "icon.ico"))
    out = Path(ap.parse_args().out)
    pygame.init()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(ico_bytes())
    print(out)


if __name__ == "__main__":
    main()
