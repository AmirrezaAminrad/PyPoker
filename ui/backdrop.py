"""Shared screen backdrop: gradient + corner vignette + gold glow.

Menu, settings and help all sit on the same backdrop so the static screens
read as one family; the menu adds its own hero glow on top.
"""
from __future__ import annotations

import pygame

from gfx import fonts, theme

_cache: dict[tuple[int, int], pygame.Surface] = {}
_CACHE_KEEP = 3   # window resizes mint new sizes; don't hoard old surfaces


def clear() -> None:
    """Drop cached surfaces (called on pygame restart alongside fonts)."""
    _cache.clear()


def build(w: int, h: int) -> pygame.Surface:
    """Rendered once per size and cached; safe to call every frame."""
    key = (w, h)
    bg = _cache.get(key)
    if bg is not None:
        return bg
    while len(_cache) >= _CACHE_KEEP:
        _cache.pop(next(iter(_cache)))
    bg = pygame.Surface((w, h))
    steps = max(2, h // 4)
    for i in range(steps):
        col = theme.mix(theme.BACKDROP_TOP, theme.BACKDROP_BOTTOM,
                        i / (steps - 1))
        pygame.draw.rect(bg, col, (0, i * h // steps, w, h // steps + 1))
    # corner vignette: stacked rect rings on an alpha layer (drawing with
    # alpha directly on an opaque surface is ignored by pygame)
    vign = pygame.Surface((w, h), pygame.SRCALPHA)
    step, frames = 18, 18
    for i in range(frames):
        inset = (frames - i) * step
        a = int(46 * (i + 1) / frames)
        pygame.draw.rect(vign, (0, 0, 0, a),
                         (inset // 2 - step, inset // 2 - step,
                          w - inset + 2 * step, h - inset + 2 * step),
                         width=step, border_radius=80)
    bg.blit(vign, (0, 0))
    f = fonts.font(130, bold=True)
    for ch, fx, fy in (("♠", 0.10, 0.34), ("♥", 0.90, 0.26),
                       ("♦", 0.84, 0.74), ("♣", 0.16, 0.80)):
        s = f.render(ch, True, theme.ACCENT)
        s.set_alpha(11)
        bg.blit(s, s.get_rect(center=(int(w * fx), int(h * fy))))
    _cache[key] = bg
    return bg
