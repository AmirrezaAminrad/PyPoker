"""Lightweight tween animations: deck shuffles, card deals, card flips,
chip flights.

Animations are cosmetic overlays: the underlying draw still renders the final
state, and GameScreen tells us which card slots are mid-flight so the static
draw can skip them.
"""
from __future__ import annotations

import math
import random

import pygame

from . import theme


def ease_out(t: float) -> float:
    return 1 - (1 - t) ** 3


def ease_in_out(t: float) -> float:
    return t * t * (3 - 2 * t)


class Anim:
    """One-shot timed animation with optional start delay."""

    def __init__(self, duration: float, delay: float = 0.0, on_done=None):
        self.duration = max(0.001, duration)
        self.delay = delay
        self.t = 0.0
        self.done = False
        self.on_done = on_done

    def update(self, dt: float) -> None:
        if self.done:
            return
        if self.delay > 0:
            self.delay -= dt
            return
        self.t += dt / self.duration
        if self.t >= 1.0:
            self.t = 1.0
            self.done = True
            if self.on_done:
                self.on_done()

    @property
    def progress(self) -> float:
        return 0.0 if self.delay > 0 else min(1.0, self.t)

    def draw(self, surface: pygame.Surface) -> None:  # pragma: no cover
        raise NotImplementedError


class MoveCard(Anim):
    """A card surface flying from one point to another with easing + arc."""

    def __init__(self, surf: pygame.Surface, start, end, duration: float,
                 delay: float = 0.0, arc: int = 40, hide_delayed: bool = False):
        super().__init__(duration, delay)
        self.hide_delayed = hide_delayed    # a ShuffleDeck draws the deck meanwhile
        self.surf = surf
        self.start = start
        self.end = end
        self.arc = arc
        # one shadow surface per flight (not per frame)
        self.shadow = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        self.shadow.fill((0, 0, 0, 60))

    def draw(self, surface: pygame.Surface) -> None:
        if self.hide_delayed and self.delay > 0:
            return
        p = ease_out(self.progress)
        x = self.start[0] + (self.end[0] - self.start[0]) * p
        y = self.start[1] + (self.end[1] - self.start[1]) * p
        y -= math.sin(p * math.pi) * self.arc
        surface.blit(self.shadow, (x + 3, y + 4))
        surface.blit(self.surf, (x, y))


class FlipCard(Anim):
    """Board card reveal: back shrinks to a sliver, then the face opens up."""

    def __init__(self, face: pygame.Surface, back: pygame.Surface, pos,
                 duration: float = 0.35, delay: float = 0.0):
        super().__init__(duration, delay)
        self.face = face
        self.back = back
        self.pos = pos

    def draw(self, surface: pygame.Surface) -> None:
        p = ease_in_out(self.progress)
        show_face = p >= 0.5
        frac = abs(2 * p - 1)  # 1 -> 0 -> 1
        src = self.face if show_face else self.back
        w = max(2, int(src.get_width() * frac))
        h = src.get_height()
        scaled = pygame.transform.smoothscale(src, (w, h))
        surface.blit(scaled, (self.pos[0] + (src.get_width() - w) // 2, self.pos[1]))


class FlyChip(Anim):
    """A chip, or a plaque of value `plaque` (0 = chip), flying from A to B
    (bets to pot, pot to winner)."""

    def __init__(self, start, end, color, duration: float = 0.4,
                 delay: float = 0.0, radius: int = 13, plaque: int = 0):
        super().__init__(duration, delay)
        self.start = start
        self.end = end
        self.color = color
        self.radius = radius
        self.plaque = plaque

    def draw(self, surface: pygame.Surface) -> None:
        p = ease_in_out(self.progress)
        x = self.start[0] + (self.end[0] - self.start[0]) * p
        y = self.start[1] + (self.end[1] - self.start[1]) * p
        r = self.radius
        if self.plaque:
            w = int(r * 2.6)
            h = max(8, int(w / 1.5))        # plaques are 3:2 rectangles
            shadow = pygame.Rect(0, 0, w, h)
            shadow.center = (int(x) + 2, int(y) + 3)
            pygame.draw.rect(surface, (0, 0, 0), shadow,
                             border_radius=max(1, h // 6))
            theme.draw_plaque_face(surface, (x - 2, y - 3), w, h, self.plaque)
            return
        pygame.draw.circle(surface, (0, 0, 0), (int(x) + 2, int(y) + 2), r)
        theme.draw_chip(surface, (x, y), r, self.color,
                        spin=self.progress * 3.0)


class ShuffleDeck(Anim):
    """The dealer shuffling the deck at the deck spot before the deal.
    Styles: riffle, overhand, strip, wash (unknown styles riffle). Pure
    eye candy: the engine's deck order does not depend on it. After the
    shuffle the squared deck stays put for `hold` seconds while the deal
    flies out of it; `on_shuffled` fires when the shuffle itself ends."""

    CARDS = 14      # visible cards; enough to read as a deck

    def __init__(self, back: pygame.Surface, pos, style: str,
                 duration: float = 1.0, delay: float = 0.0,
                 hold: float = 0.0, on_shuffled=None):
        super().__init__(duration + hold, delay)
        self.shuffle_frac = max(1e-6, duration / (duration + hold))             if duration + hold > 0 else 1.0
        self.on_shuffled = on_shuffled
        self.back = back
        self.pos = pos
        self.w, self.h = back.get_size()
        self.style = style
        self.shadow = pygame.Surface(back.get_size(), pygame.SRCALPHA)
        self.shadow.fill((0, 0, 0, 50))
        rng = random.Random(7)          # fixed jitter: same look every hand
        self.jitter = [(rng.uniform(-1, 1), rng.uniform(-1, 1))
                       for _ in range(self.CARDS)]
        self.wash = [(rng.uniform(0, math.tau), rng.uniform(0.35, 1.0),
                      rng.uniform(0, 360)) for _ in range(self.CARDS)]
        self._rot: dict[int, pygame.Surface] = {}

    # ---- primitives ----

    def _card(self, surface, x: float, y: float, angle: float = 0.0) -> None:
        if angle:
            key = int(angle // 15) % 24 * 15      # quantized: cache 24 surfaces
            if key not in self._rot:
                self._rot[key] = pygame.transform.rotate(self.back, key)
            img = self._rot[key]
            x -= (img.get_width() - self.w) / 2
            y -= (img.get_height() - self.h) / 2
            surface.blit(img, (x, y))
            return
        surface.blit(self.shadow, (x + 2, y + 3))
        surface.blit(self.back, (x, y))

    def _stack(self, surface, x: float, y: float, n: int,
               spread: float = 0.0, first: int = 0) -> float:
        """n cards squared at (x, y), each 0.7px higher; returns top card y."""
        top = y
        for i in range(n):
            jx, jy = self.jitter[(first + i) % self.CARDS]
            top = y - i * 0.7
            self._card(surface, x + jx * spread, top + jy * spread * 0.5)
        return top

    def update(self, dt: float) -> None:
        super().update(dt)
        if self.on_shuffled and self.progress >= self.shuffle_frac:
            self.on_shuffled()
            self.on_shuffled = None

    def draw(self, surface: pygame.Surface) -> None:
        p = min(1.0, self.progress / self.shuffle_frac)
        {"overhand": self._overhand, "strip": self._strip,
         "wash": self._wash}.get(self.style, self._riffle)(surface, p)

    # ---- styles ----

    def _riffle(self, surface, p: float) -> None:
        x, y = self.pos
        n, half = self.CARDS, self.CARDS // 2
        off = self.w * 0.62
        if p < 0.25:                                  # split in two halves
            t = ease_in_out(p / 0.25)
            self._stack(surface, x - off * t, y, half, 1.5 * t)
            self._stack(surface, x + off * t, y - half * 0.7 * (1 - t),
                        n - half, 1.5 * t, first=half)
        elif p < 0.8:                                 # interleave, L R L R
            t = (p - 0.25) / 0.55
            k = t * n
            landed = int(k)
            side = off * (1 - 0.35 * t)
            # left gives the even cards, right the odd; the one in the air
            # has already left its half
            left = half - (landed + 2) // 2
            right = (n - half) - (landed + 1) // 2
            ly = self._stack(surface, x - side, y, left, 1.5)
            ry = self._stack(surface, x + side, y, right, 1.5, first=half)
            top = self._stack(surface, x, y, landed, 1.0)
            if landed < n:                            # the card in the air
                f = ease_out(k - landed)
                sx, sy = (x - side, ly - 0.7 if left else y) if landed % 2 == 0                     else (x + side, ry - 0.7 if right else y)
                ty = top - 0.7 if landed else y
                self._card(surface, sx + (x - sx) * f,
                           sy + (ty - sy) * f - math.sin(f * math.pi) * 10)
        else:                                         # square up with a bridge
            t = (p - 0.8) / 0.2
            lift = math.sin(t * math.pi) * self.h * 0.06
            self._stack(surface, x, y - lift, n, 1.0 - t)

    def _overhand(self, surface, p: float) -> None:
        x, y = self.pos
        n, chunk, cycles = self.CARDS, 6, 3
        c = min(cycles - 1, int(p * cycles))
        t = p * cycles - c
        base = n - chunk
        top = self._stack(surface, x, y, base, 0.6)
        lift_x, lift_y = self.w * 0.6, self.h * 0.08     # stay below the pot
        if t < 0.35:                                  # lift the chunk up
            f = ease_in_out(t / 0.35)
            self._stack(surface, x + lift_x * f, top - 0.7 + lift_y * f,
                        chunk, 0.6, first=base + c)
            return
        f = (t - 0.35) / 0.65                         # peel it off in packets
        dropped = min(chunk, int(f * 3) * 2)
        y_top = self._stack(surface, x, top - 0.7, dropped, 1.2, first=c)
        held = chunk - dropped
        if held:
            g = (f * 3) % 1.0
            hy = top + lift_y - dropped * 0.7
            # the next packet falls from the hand onto the pile
            if held >= 2:
                py = hy + (y_top - 0.7 - hy) * ease_out(min(1.0, g * 1.6))
                self._stack(surface, x + lift_x * (1 - g), py, 2, 0.8,
                            first=dropped + c)
            if held > 2:
                self._stack(surface, x + lift_x, hy - 1.4, held - 2, 0.6,
                            first=dropped + 2 + c)

    def _strip(self, surface, p: float) -> None:
        x, y = self.pos
        packets = (4, 3, 4, 3)
        dest = x + self.w * 1.15
        if p >= 0.75:                                 # carry the pile back
            t = ease_in_out((p - 0.75) / 0.25)
            self._stack(surface, dest + (x - dest) * t, y, self.CARDS, 0.8 * (1 - t))
            return
        t = p / 0.75 * len(packets)
        i = min(len(packets) - 1, int(t))
        f = ease_in_out(t - i)
        done = sum(packets[:i])
        left = self.CARDS - done - packets[i]
        top = self._stack(surface, x, y, left, 0.4)
        pile = self._stack(surface, dest, y, done, 0.8, first=left)
        sy = top - 0.7 if left else y
        ty = pile - 0.7 if done else y
        self._stack(surface, x + (dest - x) * f, sy + (ty - sy) * f,
                    packets[i], 0.4, first=left + done)

    def _wash(self, surface, p: float) -> None:
        x, y = self.pos
        if p < 0.2:
            spread = ease_in_out(p / 0.2)
        elif p > 0.75:
            spread = ease_in_out((1 - p) / 0.25)
        else:
            spread = 1.0
        if spread < 0.02:
            self._stack(surface, x, y, self.CARDS)
            return
        cx, cy = x, y + self.h * 0.35
        r = self.w * 0.9 * spread
        for i, (a0, rad, rot0) in enumerate(self.wash):
            turn = 1 if i % 2 else -0.7               # hands swirl both ways
            a = a0 + p * math.tau * 1.1 * turn
            px = cx + math.cos(a) * r * rad
            py = cy + math.sin(a) * r * rad * 0.55
            self._card(surface, px, py,
                       (rot0 + p * 300 * turn) * spread or 0.0)


class Animations:
    """Container driving all active overlays."""

    def __init__(self):
        self.items: list[Anim] = []

    def add(self, anim: Anim) -> None:
        self.items.append(anim)

    def update(self, dt: float) -> None:
        for anim in self.items:
            anim.update(dt)
        self.items = [a for a in self.items if not a.done]

    def draw(self, surface: pygame.Surface) -> None:
        for anim in self.items:
            anim.draw(surface)

    def clear(self) -> None:
        self.items.clear()

    def __len__(self) -> int:
        return len(self.items)
