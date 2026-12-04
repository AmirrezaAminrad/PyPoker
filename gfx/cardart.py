"""Card rendering library.

CardRenderer is the public interface; ProgrammaticCardRenderer draws cards
with pygame primitives (suits, pips, face letters). To switch to image
assets later, implement ImageCardRenderer(CardRenderer) with the same
methods and swap it in ui/app.py — nothing else changes.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

import math

import pygame

from pokerlib import Card, Rank, Suit

from . import fonts, theme

_SUIT_FONT_PATHS: dict[str, str] = {}  # future: custom fonts


class CardRenderer(ABC):
    """Renders a Card to a pygame Surface at the requested size."""

    @abstractmethod
    def face(self, card: Card, size: tuple[int, int]) -> pygame.Surface: ...

    @abstractmethod
    def back(self, size: tuple[int, int]) -> pygame.Surface: ...


class _Cache:
    """Memoize surfaces by key; Surfaces are immutable as we use them."""

    def __init__(self):
        self._store: dict = {}

    def get(self, key, factory):
        if key not in self._store:
            self._store[key] = factory()
        return self._store[key]


def _rounded_rect(w, h, r, color) -> pygame.Surface:
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(surf, color, (0, 0, w, h), border_radius=r)
    return surf


def _v_gradient(w, h, top, bottom) -> pygame.Surface:
    """Subtle vertical gradient surface (cached by callers)."""
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    steps = max(2, h // 3)
    for i in range(steps):
        col = theme.mix(top, bottom, i / (steps - 1))
        pygame.draw.rect(surf, col, (0, i * h // steps, w, h // steps + 1))
    return surf


class ProgrammaticCardRenderer(CardRenderer):
    """Vector-drawn cards. No asset files needed."""

    def __init__(self):
        self._cache = _Cache()

    def _font(self, size: int, bold: bool = True,
              serif: bool = False) -> pygame.font.Font:
        return fonts.font(size, bold=bold, serif=serif)

    # ---------- public ----------

    def face(self, card: Card, size: tuple[int, int]) -> pygame.Surface:
        return self._cache.get(("face", card.code, size), lambda: self._draw_face(card, size))

    def back(self, size: tuple[int, int]) -> pygame.Surface:
        return self._cache.get(
            ("back", theme.card_back_key(), size),
            lambda: self._draw_back(size))

    # ---------- drawing ----------

    def _face_base(self, w: int, h: int, scale: float) -> pygame.Surface:
        """Cream gradient face with border and hairline frame (memoized)."""
        def build():
            r = int(theme.CARD_RADIUS * scale)
            base = _rounded_rect(w, h, r, theme.CARD_BORDER)
            base.blit(_v_gradient(w - 4, h - 4,
                                  theme.CARD_FACE_BG, theme.CARD_FACE_BG_LOW),
                      (2, 2))
            m = int(4 * scale)
            pygame.draw.rect(base, theme.CARD_HAIRLINE, (m, m, w - 2 * m, h - 2 * m), 1)
            return base
        return self._cache.get(("face_base", w, h), build)

    def _draw_face(self, card: Card, size: tuple[int, int]) -> pygame.Surface:
        w, h = size
        scale = h / theme.CARD_H
        surf = self._face_base(w, h, scale).copy()

        color = theme.RED_SUIT if card.suit.is_red else theme.BLACK_SUIT
        rank_font = self._font(max(9, int(14 * scale)), serif=True)
        suit_font = self._font(max(9, int(11 * scale)))

        # corners: rank over suit, top-left and bottom-right (rotated)
        rank_surf = rank_font.render(card.rank.symbol, True, color)
        suit_surf = suit_font.render(card.suit.symbol, True, color)
        pad = int(5 * scale)
        surf.blit(rank_surf, (pad, pad))
        surf.blit(suit_surf, (pad, pad + rank_surf.get_height()))

        rank_flipped = pygame.transform.rotate(rank_surf, 180)
        suit_flipped = pygame.transform.rotate(suit_surf, 180)
        surf.blit(rank_flipped, (w - pad - rank_flipped.get_width(),
                                 h - pad - rank_surf.get_height() - suit_surf.get_height()))
        surf.blit(suit_flipped, (w - pad - suit_flipped.get_width(),
                                 h - pad - suit_flipped.get_height()))

        # center: big suit symbol for aces, framed letter for faces, pip grid
        center_y = h // 2
        if card.rank in _FACE_RANKS:
            letter = self._font(int(28 * scale), serif=True) \
                .render(_FACE_LETTERS[card.rank], True, color)
            surf.blit(letter, letter.get_rect(
                center=(w // 2, center_y - int(13 * scale))))
            small = self._font(int(12 * scale)) \
                .render(card.suit.symbol, True, color)
            surf.blit(small, small.get_rect(
                center=(w // 2, center_y + int(19 * scale))))
        elif card.rank == Rank.ACE:
            big = self._font(int(46 * scale))
            text = big.render(card.suit.symbol, True, color)
            surf.blit(text, text.get_rect(center=(w // 2, center_y)))
        else:
            self._draw_pips(surf, card, color, scale)
        return surf

    def _draw_pips(self, surf: pygame.Surface, card: Card, color, scale: float) -> pygame.Surface:
        w, h = surf.get_size()
        n = _PIP_COUNT[card.rank]
        # denser layouts get smaller pips so 7-10 don't turn to clutter
        pip_size = int(17 * scale) if n < 7 else int(11 * scale) if n == 10 else int(13 * scale)
        pip_font = self._font(max(12, pip_size))
        pip = pip_font.render(card.suit.symbol, True, color)
        pw, ph = pip.get_size()
        mx = w * (0.16 if n == 10 else 0.18)  # columns sit clear of the corner indexes
        my = h * (0.26 if n == 10 else 0.25)  # rows span the middle, clear of the index
        cx, cy = w / 2, h / 2
        positions = _PIP_LAYOUTS[n]
        for fx, fy in positions:
            x = int(cx + fx * mx - pw / 2)
            y = int(cy + fy * my - ph / 2)
            p = pip
            if fy > 0.3:  # bottom pips point down (rotated), as on real cards
                p = pygame.transform.rotate(pip, 180)
            surf.blit(p, (x, y))
        return surf

    def _draw_back(self, size: tuple[int, int]) -> pygame.Surface:
        w, h = size
        back = theme.active_card_back()
        main, accent = back["main"], back["accent"]
        trim, emblem = back["trim"], back["emblem"]
        scale = h / theme.CARD_H
        r = int(theme.CARD_RADIUS * scale)
        surf = _rounded_rect(w, h, r, trim)
        inner = _rounded_rect(w - 6, h - 6, r, main)
        # dim crosshatch drawn inside the dark ground only
        dim = theme.mix(main, accent, 0.45)
        step = int(11 * scale)
        for y in range(-h, h + step, step):
            pygame.draw.line(inner, dim, (0, y), (w, y + h), 1)
            pygame.draw.line(inner, dim, (w, y), (0, y + h), 1)
        surf.blit(inner, (3, 3))
        # double pinstripe frame in the trim color
        m = int(6 * scale)
        pygame.draw.rect(surf, theme.mix(main, trim, 0.75),
                         (m, m, w - 2 * m, h - 2 * m), 1,
                         border_radius=max(2, r - 3))
        m2 = m + int(3 * scale)
        pygame.draw.rect(surf, theme.mix(main, trim, 0.4),
                         (m2, m2, w - 2 * m2, h - 2 * m2), 1,
                         border_radius=max(2, r - 5))
        # center emblem: trim ring around a pale spade
        cx, cy = w // 2, h // 2
        r1 = int(15 * scale)
        pygame.draw.circle(surf, trim, (cx, cy), r1, 2)
        pygame.draw.circle(surf, theme.mix(main, (0, 0, 0), 0.35),
                           (cx, cy), r1 - 2)
        # spade: flipped heart curve + stem, drawn 8x and smooth-scaled,
        # then blitted by its bounding box so it is centered in the ring
        ss, hgt = 8, max(8, round(1.15 * r1))
        pts = [(16 * math.sin(t) ** 3,
                13 * math.cos(t) - 5 * math.cos(2 * t)
                - 2 * math.cos(3 * t) - math.cos(4 * t))
               for t in (k * math.pi / 90 for k in range(180))]
        top, bot = min(y for _, y in pts), max(y for _, y in pts)
        unit = hgt * ss / (1.2 * (bot - top))      # body ~83% of the height
        big = pygame.Surface((int(34 * unit) + 4, hgt * ss), pygame.SRCALPHA)
        bx = big.get_width() / 2
        poly = [(bx + x * unit, (y - top) * unit) for x, y in pts]
        pygame.draw.polygon(big, emblem, poly)
        sb = (bot - top) * unit
        pygame.draw.polygon(big, emblem, [
            (bx, sb - 5 * unit), (bx - 4 * unit, hgt * ss - 1),
            (bx + 4 * unit, hgt * ss - 1)])
        sm = pygame.transform.smoothscale(
            big, (max(1, big.get_width() // ss), hgt))
        ink = sm.get_bounding_rect()
        surf.blit(sm, (cx - ink.centerx, cy - ink.centery))
        return surf


_FACE_RANKS = {Rank.JACK, Rank.QUEEN, Rank.KING}
_FACE_LETTERS = {Rank.JACK: "J", Rank.QUEEN: "Q", Rank.KING: "K"}

_PIP_COUNT = {
    Rank.TWO: 2, Rank.THREE: 3, Rank.FOUR: 4, Rank.FIVE: 5, Rank.SIX: 6,
    Rank.SEVEN: 7, Rank.EIGHT: 8, Rank.NINE: 9, Rank.TEN: 10,
}

# Grid positions (x, y) in fractions around center.
_PIP_LAYOUTS = {
    2: [(0, -1), (0, 1)],
    3: [(0, -1), (0, 0), (0, 1)],
    4: [(-1, -1), (1, -1), (-1, 1), (1, 1)],
    5: [(-1, -1), (1, -1), (0, 0), (-1, 1), (1, 1)],
    6: [(-1, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (1, 1)],
    7: [(-1, -1), (1, -1), (0, -0.5), (-1, 0), (1, 0), (-1, 1), (1, 1)],
    8: [(-1, -1), (1, -1), (0, -0.5), (-1, 0), (1, 0), (-1, 1), (1, 1), (0, 0.5)],
    9: [(-1, -1), (1, -1), (-1, -0.33), (1, -0.33), (0, 0), (-1, 0.33), (1, 0.33), (-1, 1), (1, 1)],
    # 10: side rows spaced so pips (14px tall at table size) never touch
    10: [(-1, -0.8), (1, -0.8), (-1, -0.27), (1, -0.27), (-1, 0.27), (1, 0.27),
         (-1, 0.8), (1, 0.8), (0, -0.46), (0, 0.46)],
}
