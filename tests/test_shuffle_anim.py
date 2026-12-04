"""Shuffle styles: every style animates start to finish, the deck holds for
the deal, and an unknown saved style falls back to riffle."""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from gfx.anim import ShuffleDeck  # noqa: E402
from ui.config import SHUFFLE_STYLES, Settings  # noqa: E402


class TestShuffleDeck(unittest.TestCase):
    def test_styles_draw_whole_run(self):
        surface = pygame.Surface((400, 300))
        back = pygame.Surface((50, 70))
        for style in SHUFFLE_STYLES:
            fired = []
            anim = ShuffleDeck(back, (170, 110), style, 1.0, hold=0.5,
                               on_shuffled=lambda: fired.append(1))
            steps = 0
            while not anim.done:
                anim.draw(surface)
                anim.update(1 / 60)
                steps += 1
            self.assertEqual(fired, [1], style)
            self.assertAlmostEqual(steps / 60, 1.5, delta=0.05)

    def test_riffle_shows_each_card_once(self):
        surface = pygame.Surface((400, 300))
        anim = ShuffleDeck(pygame.Surface((50, 70)), (170, 110), "riffle", 1.0)
        drawn = []
        anim._card = lambda *a, **k: drawn.append(1)
        while not anim.done:
            drawn.clear()
            anim.draw(surface)
            self.assertEqual(len(drawn), ShuffleDeck.CARDS, anim.progress)
            anim.update(1 / 60)

    def test_zero_shuffle_with_hold_draws(self):
        anim = ShuffleDeck(pygame.Surface((50, 70)), (0, 0), "wash", 0.0, hold=0.3)
        anim.update(0.1)
        anim.draw(pygame.Surface((200, 200)))

    def test_unknown_style_clamps(self):
        s = Settings(shuffle_style="juggle")
        s.clamp()
        self.assertEqual(s.shuffle_style, "riffle")


if __name__ == "__main__":
    unittest.main()
