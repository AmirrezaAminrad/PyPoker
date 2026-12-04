"""Cached system fonts.

pygame.font.SysFont is surprisingly expensive to construct, and the old GUI
built fresh fonts every frame. All call sites now go through font(), which
memoizes by (family, bold, size).
"""
from __future__ import annotations

import pygame

# Font stacks (first installed match wins). Palatino leads the display stack
# for its high-contrast, old-world casino elegance; Georgia and Times stand in
# where it is not installed.
UI = "arial"
DISPLAY = "palatino linotype,book antiqua,palatino,georgia,times new roman,arial"

_cache: dict[tuple[str, bool, int], pygame.font.Font] = {}


def font(size: int, bold: bool = False, serif: bool = False) -> pygame.font.Font:
    key = (DISPLAY if serif else UI, bool(bold), int(size))
    f = _cache.get(key)
    if f is None:
        f = pygame.font.SysFont(key[0], int(size), bold=bold)
        _cache[key] = f
    return f


def clear_cache() -> None:
    """Drop cached fonts. Must run whenever pygame is re-initialized —
    Font objects from a previous SDL session are stale and segfault."""
    _cache.clear()
