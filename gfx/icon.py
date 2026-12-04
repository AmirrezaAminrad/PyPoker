"""App icon, drawn in code: a black-and-gold casino chip with a gold spade
on Royale felt. Used for the window icon and, via tools/make_icon.py, the
exe icon."""
from __future__ import annotations

import io
import math
import struct

import pygame

from gfx import theme

ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def _spade(surface: pygame.Surface, cx: float, cy: float, h: float, color) -> None:
    """Spade of height h centred on (cx, cy): an upside-down heart curve
    (point up) over a stem with concave, flared sides."""
    k = h / 40                     # heart curve spans y -17..12, plus the stem below
    origin = cy - h / 2 + 17 * k   # heart's point (y = -17) lands on the spade's top
    body = []
    for i in range(240):
        t = i * math.tau / 240
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        body.append((cx + x * k, origin + y * k))
    pygame.draw.polygon(surface, color, body)
    neck, base = origin + 3 * k, cy + h / 2   # neck overlaps the heart's cusp
    left = [(cx - (1 + 8 * u * u) * k, neck + (base - neck) * u) for u in
            (j / 12 for j in range(13))]
    pygame.draw.polygon(surface, color, left + [(2 * cx - x, y) for x, y in reversed(left)])


def make_icon(size: int = 32) -> pygame.Surface:
    """The icon at size x size, drawn 4x larger and smoothscaled for clean edges."""
    big = 4 * max(size, 64)
    s = pygame.Surface((big, big), pygame.SRCALPHA)
    c = big / 2
    felt = theme.FELT_STYLES["royale"]["felt"]
    pygame.draw.circle(s, theme.ACCENT_DIM, (c, c), c)                  # brass rim
    pygame.draw.circle(s, theme.PANEL_DARK, (c, c), c * 0.94)          # black chip body
    for i in range(8):                                                 # gold edge inserts
        a0 = i * math.tau / 8 - math.tau / 32
        a1 = a0 + math.tau / 16
        pts = [(c + math.cos(a) * rr, c + math.sin(a) * rr)
               for rr, angs in ((c * 0.94, (a0, a1)), (c * 0.68, (a1, a0)))
               for a in (angs[0] + (angs[1] - angs[0]) * t / 8 for t in range(9))]
        pygame.draw.polygon(s, theme.ACCENT, pts)
    pygame.draw.circle(s, theme.ACCENT, (c, c), c * 0.66)              # gold inner ring
    pygame.draw.circle(s, felt, (c, c), c * 0.6)                       # felt centre
    _spade(s, c, c * 1.02, big * 0.44, theme.GOLD_PALE)
    return pygame.transform.smoothscale(s, (size, size))


def _ico_image(n: int) -> bytes:
    """One .ico image: PNG at 256 px, a 32-bit BMP (DIB) below that, the
    conventional layout every Windows icon API decodes natively."""
    icon = make_icon(n)
    if n >= 256:
        buf = io.BytesIO()
        pygame.image.save(icon, buf, "icon.png")
        return buf.getvalue()
    pixels = pygame.image.tobytes(icon, "BGRA", True)    # DIB rows run bottom-up
    mask = bytes(((n + 31) // 32) * 4 * n)                # AND mask unused: alpha wins
    header = struct.pack("<IiiHHIIiiII", 40, n, 2 * n, 1, 32, 0,
                         len(pixels) + len(mask), 0, 0, 0, 0)
    return header + pixels + mask


def ico_bytes(sizes=ICO_SIZES) -> bytes:
    """A Windows .ico holding one image per size."""
    images = [_ico_image(n) for n in sizes]
    out = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    for n, img in zip(sizes, images):
        out += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(img), offset)
        offset += len(img)
    return out + b"".join(images)
